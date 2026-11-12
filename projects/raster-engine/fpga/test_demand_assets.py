"""RD01 file preflight and selective reload through the real shared arbiter."""
import unittest
from fpga.test_scene_reload import SceneReloadTests as _Fixture
from fpga.scene_assets import load_shared_font, collect_reload
from fpga.demand_assets import load_shared_demand
from fpga.demand_compile import compile_scene
from fpga.test_demand_compile import scene
import pypeline as p


class DemandAssetHardwareTests(unittest.TestCase):
    def setUp(self):
        _Fixture.setUp(self)
        self.scene = compile_scene(scene()).to_bytes()
        self.files[1] = self.scene

    def tick(self, reload=0, clear=0):
        font = p.sim_call(load_shared_font, self.font_port, 1, 0, reload, clear)
        scene = p.sim_call(load_shared_demand, self.scene_port, 1, reload, clear)
        shared = p.sim_call(self.arbiter, 0, font.command, scene.command, 0)
        self.font_port, self.scene_port = shared.font, shared.scene
        status = p.sim_call(collect_reload, reload, font.done, scene.done)
        self.font_writes += int(font.font.write_enable)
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
