"""Native qualification of the isolated production Unicode memory path."""
import unittest
import pypeline as p
from fpga.demand_codepoint_boot import make_codepoint_flash_boot
from fpga.demand_loader import demand_load_t
from tests.python.test_hardware import HardwareTests as _Base


class CodepointBootHardwareTests(unittest.TestCase):
    def setUp(self):
        _Base.setUp(self)
        self.words = (0,65,0x2500,0x1f600,0x10ffff)
        self.boot = make_codepoint_flash_boot(self.words)
        self.idle = p.sim_zero(demand_load_t)

    def tick(self, address=0, read=0, **fields):
        return p.sim_call(self.boot,self.idle._replace(**fields),address,read)

    def populate(self, *, corrupt=False):
        for i,word in enumerate(self.words):
            self.assertFalse(self.tick().ready)
            out = self.tick(index=i,data=word ^ (0x10000 if corrupt and i==3 else 0),codepoint_write=1)
            self.assertFalse(out.ready or out.error)

    def verify(self):
        for cycle in range(4100):
            out = self.tick(ready=1,codepoint_count=len(self.words))
            if out.ready or out.error:
                return cycle,out
            self.assertFalse(out.valid)
        self.fail('readback failed to retire')

    def test_population_full_depth_readback_and_renderer_reads(self):
        self.populate()
        cycle,out = self.verify()
        self.assertTrue(out.ready)
        self.assertFalse(out.error)
        self.assertGreaterEqual(cycle,4096)
        for i,address in enumerate((0,1,2,3,4,5,4095,0)):
            out = self.tick(address=address,read=1,ready=1,codepoint_count=len(self.words))
            if i:
                previous = (0,1,2,3,4,5,4095,0)[i-1]
                self.assertTrue(out.valid)
                self.assertEqual(out.data,self.words[previous] if previous<len(self.words) else 0)
        self.tick(index=0,data=65,codepoint_write=1,ready=1,codepoint_count=len(self.words))
        self.assertTrue(self.tick().error)

    def test_corrupted_upper_byte_is_rejected(self):
        self.populate(corrupt=True)
        _,out = self.verify()
        self.assertTrue(out.error)
        self.assertFalse(out.ready)

    def test_missing_records_are_rejected(self):
        _,out = self.verify()
        self.assertTrue(out.error)
        self.assertFalse(out.ready)

    def test_wrong_published_count_is_rejected(self):
        self.populate()
        self.tick(ready=1,codepoint_count=len(self.words)-1)
        self.assertTrue(self.tick().error)

    def test_misordered_address_is_rejected(self):
        self.tick(index=1,data=65,codepoint_write=1)
        self.assertTrue(self.tick().error)

    def test_invalid_unicode_is_rejected(self):
        self.tick(index=0,data=0xd800,codepoint_write=1)
        self.assertTrue(self.tick().error)

    def test_loader_error_is_terminal(self):
        self.tick(error=1)
        self.assertTrue(self.tick().error)


class CodepointAssetHardwareTests(unittest.TestCase):
    def setUp(self):
        from tests.python.test_scene_reload import SceneReloadTests
        from tests.python.test_demand_compile import scene
        from fpga.rounded_format import compile_rounded_scene
        from fpga.rounded_assets import load_rounded_scene
        from fpga.demand_layout import font_layout_signature
        from hardware.file_bus import file_command_t
        _Base.setUp(self)
        SceneReloadTests.setUp(self)
        self.loader = load_rounded_scene
        self.idle_command = p.sim_zero(file_command_t)
        self.image = compile_rounded_scene(scene(
            [dict(x=0,y=0,w=300,h=100,layer=8,buffer_ptr='a')],
            buffers={'a':'A─😀Z'}),self.font)
        self.files[1] = self.image.to_bytes()
        self.words = self.image.codepoints
        self.assertTrue(self.words)
        self.boot = make_codepoint_flash_boot(self.words)
        self.font_layout = font_layout_signature(self.font)
        self.writes = []
        self.complete_cycles = 0

    def tick(self, grant=1, address=0, read=0):
        out = p.sim_call(self.loader,self.scene_port,0,0,grant,self.font_layout)
        bus = p.sim_call(self.arbiter,0,self.idle_command,out.command,0)
        self.scene_port = bus.scene
        a = out.assets
        if a.codepoint_write:
            self.assertFalse(a.ready)
            self.writes.append((int(a.index),int(a.data)))
        verified = p.sim_call(self.boot,a,address,read)
        if a.ready:
            self.complete_cycles += 1
        if verified.ready:
            self.assertTrue(a.ready)
            self.assertGreaterEqual(self.complete_cycles,4097)
            self.assertEqual(self.writes,list(enumerate(self.words)))
        else:
            self.assertFalse(verified.valid)
        return out,bus,verified

    def finish(self):
        for _ in range(40000):
            out,bus,verified = self.tick()
            if (verified.ready or verified.error) and not (out.busy or bus.busy):
                return out,verified
        self.fail(f'codepoint initialization did not retire: {self.reads}, {self.writes}')

    def test_preflight_copy_and_full_depth_readback(self):
        for _ in range(len(self.files[1])+200):
            out,_,verified = self.tick(grant=0)
            self.assertFalse(out.error or verified.error or verified.ready)
        reads = [(1,0,4096),(1,4096,len(self.files[1])-4096)]
        self.assertEqual(self.reads,reads)
        self.assertEqual(self.writes,[])
        out,verified = self.finish()
        self.assertTrue(out.assets.ready and verified.ready)
        self.assertFalse(out.error or verified.error)
        self.assertEqual(self.reads,reads*2)
        self.assertEqual(self.opens,[1])
        addresses = tuple(range(len(self.words)))+(len(self.words),4095,0)
        for i,address in enumerate(addresses):
            _,_,verified = self.tick(address=address,read=1)
            if i:
                prior = addresses[i-1]
                self.assertTrue(verified.valid)
                self.assertEqual(verified.data,self.words[prior] if prior<len(self.words) else 0)

    def test_bad_checksum_prevents_any_codepoint_write(self):
        bad = bytearray(self.files[1]); bad[0x100] ^= 1
        self.files[1] = bytes(bad)
        out,verified = self.finish()
        self.assertTrue(out.error and verified.error)
        self.assertFalse(out.assets.ready or verified.ready)
        self.assertEqual(self.writes,[])
