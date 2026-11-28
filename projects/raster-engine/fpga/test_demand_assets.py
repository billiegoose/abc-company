"""RD03 file preflight and selective reload through the real shared arbiter."""
import unittest
from fpga.test_scene_reload import SceneReloadTests as _Fixture
from fpga.scene_assets import load_shared_font, collect_reload
from fpga.demand_assets import load_shared_demand
from fpga.demand_compile import compile_scene
from fpga.test_demand_compile import scene
from fpga.test_font_v2 import changed_font
import pypeline as p


class DemandAssetHardwareTests(unittest.TestCase):
    def setUp(self):
        _Fixture.setUp(self)
        self.scene = compile_scene(scene()).to_bytes()
        self.files[1] = self.scene
        self.font_ram = [0]*1024
        self.font_data = 0

    def tick(self, reload=0, clear=0):
        font = p.sim_call(load_shared_font, self.font_port, 1, 0, reload, clear, 1, 1, self.font_data)
        if font.packing.read_enable:
            self.font_data = self.font_ram[font.packing.read_address]
        if font.font.write_enable:
            self.font_ram[font.font.write_address] = font.font.write_data
        if font.packing.write_enable:
            self.font_ram[font.packing.write_address] = font.packing.write_data
        scene = p.sim_call(load_shared_demand, self.scene_port, 1, reload, clear)
        shared = p.sim_call(self.arbiter, 0, font.command, scene.command, 0)
        self.font_port, self.scene_port = shared.font, shared.scene
        status = p.sim_call(collect_reload, reload, font.done, scene.done)
        self.font_writes += int(font.font.write_enable | font.packing.write_enable)
        self.scene_writes += int(scene.assets.palette_write or scene.assets.edge_write or
                                 scene.assets.text_write or scene.assets.codepoint_write)
        self.completed += int(status.done)
        self.assertFalse(shared.font.granted and shared.scene.granted)
        return font, scene, shared, status

    def finish(self):
        return _Fixture.finish(self)

    def test_boot_unchanged_reload_and_bad_scene_preserve_active_data(self):
        font, source, _, _ = self.finish()
        self.assertTrue(font.font.ready and source.assets.ready)
        self.assertFalse(source.error)
        self.assertEqual(self.scene_writes, 64+512+64)
        self.assertEqual(self.completed, 1)
        self.font_writes = self.scene_writes = 0
        self.tick(reload=1, clear=1)
        font, source, _, _ = self.finish()
        self.assertTrue(source.assets.ready)
        self.assertEqual((self.font_writes, self.scene_writes), (0, 0))
        bad = bytearray(self.scene)
        bad[0x100] ^= 1
        self.files[1] = bytes(bad)
        self.tick(reload=1, clear=1)
        font, source, _, _ = self.finish()
        self.assertTrue(source.error)
        self.assertTrue(source.assets.ready and font.font.ready)
        self.assertEqual((self.font_writes, self.scene_writes), (0, 0))

    def test_pixel_only_reloads_keep_the_same_line_layout_binding(self):
        spec = scene([dict(x=0, y=0, w=26, h=100, layer=8, buffer_ptr='a')],
                     buffers={'a': ',<'*8})
        image = compile_scene(spec, self.font)
        self.files[1] = image.to_bytes()
        loaded, source, _, _ = self.finish()
        self.assertTrue(loaded.font.ready and source.assets.ready)
        self.assertEqual(loaded.font_layout, source.assets.font_layout)
        self.assertEqual(loaded.font_layout, image.font_layout)
        self.assertTrue(any(word >> 32 for word in self.font_ram))
        for font, compatible in ((changed_font(self.font, pattern=0, relocate_words=8), True),
                                 (changed_font(self.font, spacing=self.font.spacing+1), False)):
            self.files[0] = font.binary
            self.scene_writes = 0
            self.tick(reload=1, clear=1)
            loaded, source, _, _ = self.finish()
            self.assertTrue(loaded.font.ready and source.assets.ready)
            self.assertEqual(loaded.font_layout == source.assets.font_layout, compatible)
            self.assertEqual(self.scene_writes, 0)


class FlashCurveAssetHardwareTests(unittest.TestCase):
    def setUp(self):
        from fpga.demand_curve_flash import load_flash_curves
        from hardware.file_bus import file_command_t
        from fpga.rounded_format import CURVES_OFFSET, CURVE_WORDS
        _Fixture.setUp(self)
        self.loader = load_flash_curves
        self.idle = p.sim_zero(file_command_t)
        self.expected = bytes((i ^ (i >> 3)) & 3 for i in range(CURVE_WORDS))
        self.files[1] = bytes(CURVES_OFFSET) + self.expected
        self.writes = []

    def finish(self):
        for _ in range(4000):
            out = p.sim_call(self.loader,self.scene_port)
            shared = p.sim_call(self.arbiter,0,self.idle,out.command,0)
            self.scene_port = shared.scene
            a = out.assets
            self.assertFalse(a.edge_write or a.text_write or a.palette_write or a.codepoint_write)
            if a.curve_write:
                self.assertFalse(a.ready)
                self.writes.append((int(a.index),int(a.data)))
            if not (out.busy or shared.busy):
                return out
        self.fail('curve loader failed to retire')

    def test_read_only_curve_section(self):
        from fpga.rounded_format import CURVES_OFFSET, CURVE_WORDS
        out = self.finish()
        self.assertTrue(out.assets.ready)
        self.assertFalse(out.error)
        self.assertEqual(self.reads,[(1,CURVES_OFFSET,CURVE_WORDS)])
        self.assertEqual(self.writes,list(enumerate(self.expected)))

    def test_invalid_curve_byte_prevents_admission(self):
        from fpga.rounded_format import CURVES_OFFSET
        bad = bytearray(self.files[1]); bad[CURVES_OFFSET+517] = 4
        self.files[1] = bytes(bad)
        out = self.finish()
        self.assertTrue(out.error)
        self.assertFalse(out.assets.ready)
        self.assertEqual(self.writes,list(enumerate(self.expected[:517])))

    def test_short_file_prevents_any_write(self):
        self.files[1] = self.files[1][:-1]
        out = self.finish()
        self.assertTrue(out.error)
        self.assertFalse(out.assets.ready)
        self.assertEqual(self.writes,[])
        self.assertEqual(self.reads,[])
