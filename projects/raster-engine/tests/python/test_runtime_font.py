"""Shared-file packed font loading, independent memory and layout checks."""
import unittest
import pypeline as p
from hardware.file_bus import file_command_t
from fpga.scene_assets import load_shared_font
from tests.python.test_scene_reload import SceneReloadTests as _Fixture
from tests.python.test_hardware import HardwareTests as _Base
from tests.python.test_font_v2 import changed_font
from fpga.font_v2 import load_font
from fpga.demand_layout import font_layout_signature
from fpga.demand_font36_image import pack_font


class RuntimeFontTests(unittest.TestCase):
    def setUp(self):
        _Base.setUp(self)
        _Fixture.setUp(self)
        self.font = load_font()
        self.files[0] = self.font.binary
        self.idle = p.sim_zero(file_command_t)
        self.memory = [0] * 1024
        self.response = 0
        self.raw_writes = []
        self.converted_writes = []

    def tick(self, reload=0, grant=1, blank=1):
        out = p.sim_call(load_shared_font, self.font_port, blank, 0, reload, reload, grant, 1, self.response)
        raw, packed = out.font, out.packing
        self.assertFalse(raw.write_enable and packed.write_enable)
        writing = raw.write_enable or packed.write_enable
        if writing:
            self.assertTrue(grant)
            self.assertFalse(raw.ready)
        address = packed.write_address if packed.write_enable else raw.write_address
        value = packed.write_data if packed.write_enable else raw.write_data
        if raw.write_enable:
            self.raw_writes.append((int(address), int(value)))
        if packed.write_enable:
            self.converted_writes.append((int(address), int(value)))
        # The consumer observes the response on the clock following its
        # registered request, matching the standalone converter fixture.
        if packed.read_enable:
            self.assertFalse(writing)
            self.response = self.memory[int(packed.read_address)]
        if writing:
            self.memory[int(address)] = int(value)
        bus = p.sim_call(self.arbiter,0,out.command,self.idle,0)
        self.font_port = bus.font
        return out,bus

    def finish(self):
        for _ in range(40000):
            out,bus = self.tick()
            if not(out.busy or bus.busy):
                if not out.font.ready:
                    print(f"Font boot diagnostic: error={out.font.error}, opens={self.opens}, reads={self.reads}, raw_writes={len(self.raw_writes)}, converted_writes={len(self.converted_writes)}, last_converted={self.converted_writes[-3:]}",flush=True)
                return out
        self.fail('packed font load did not complete')

    def verify_font(self, image, out):
        self.assertTrue(out.font.ready)
        self.assertFalse(out.font.error)
        self.assertEqual(int(out.font_layout),font_layout_signature(image))
        h = image.header
        packed = pack_font(image)
        cfg = out.packed_config
        for key, expected in dict(metadata_base=h[5],rows_base=h[7],kerning_base=h[8],patterns_base=h[9],direct_map_base=(h[26]>>16)&1023,direct_first=packed.direct_first,fallback_crop_high=packed.fallback_crop_high,spacing=packed.spacing).items():
            self.assertEqual(int(getattr(cfg,key)),expected,key)
        expected = list(image.payload)
        for dest,start,count in ((h[5],0,h[10]),(h[7],packed.rows_base,(h[12]+3)//4),(h[8],packed.kerning_base,128), (h[9],packed.patterns_base,h[13]),((h[26]>>16)&1023,packed.direct_map_base,64)):
            expected[dest:dest+count] = packed.words[start:start+count]
        # Only the first 256 pattern words are transformed by the converter.
        expected[h[9]+256:h[9]+h[13]] = image.payload[h[9]+256:h[9]+h[13]]
        for address, word in enumerate(expected):
            self.assertEqual(self.memory[address],word,f'font BRAM word {address}')

    def test_boot_and_relocated_font(self):
        out = self.finish()
        self.verify_font(self.font,out)
        self.assertEqual(self.raw_writes,list(enumerate(self.font.payload)))
        self.assertEqual(len(self.converted_writes),320+self.font.header[10])
        before = len(self.raw_writes),len(self.converted_writes)
        self.tick(reload=1)
        self.assertTrue(self.finish().font.ready)
        self.assertEqual((len(self.raw_writes),len(self.converted_writes)),before)
        image = changed_font(self.font,spacing=7,pattern=0x15555,relocate_words=3)
        self.files[0] = image.binary
        self.raw_writes.clear()
        self.converted_writes.clear()
        self.tick(reload=1)
        self.verify_font(image,self.finish())
        self.assertEqual(self.raw_writes,list(enumerate(image.payload)))

    def test_invalid_candidate_does_not_overwrite_active_font(self):
        out = self.finish()
        self.assertTrue(out.font.ready)
        self.raw_writes.clear()
        self.converted_writes.clear()
        bad = bytearray(self.files[0]); bad[160] ^= 1
        self.files[0] = bytes(bad)
        self.tick(reload=1)
        out = self.finish()
        self.assertTrue(out.font.ready and out.font.error)
        self.assertFalse(self.raw_writes or self.converted_writes)
        self.assertEqual(int(out.font_layout),font_layout_signature(self.font))
