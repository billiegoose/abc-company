"""RAM-resident scene submission and single-bank commit regressions."""
from dataclasses import replace
import unittest
import pypeline as p
from hardware.file_bus import file_command_t
from tests.python.test_scene_reload import SceneReloadTests as _Fixture
from tests.python.test_hardware import HardwareTests as _Base
from tests.python.test_demand_compile import scene
from fpga.rounded_format import compile_rounded_scene, RDC2_MAX_LENGTH
from fpga.scene_ram_commit import commit_ram_scene, scene_ram_response_t, PASS_CLOCK_LIMIT
from fpga.staged_rounded_assets import load_staged_rounded_scene


class StagedRoundedAssetTests(unittest.TestCase):
    def setUp(self):
        _Base.setUp(self)
        _Fixture.setUp(self)
        self.image = compile_rounded_scene(scene(shapes=[dict(x=10,y=10,w=300,h=300,layer=3,radius=42)]), self.font, version=2)
        self.files[1] = self.image.to_bytes()
        self.idle = p.sim_zero(file_command_t)
        self.writes = {kind: [] for kind in ('palette','edge','text','curve','codepoint')}
        self.cycles = 0
        self.first_withdrawal = None
        self.first_ready = None
        self.was_ready = False

    def tick(self, reload=0, retire=0, grant=1):
        self.cycles += 1
        out = p.sim_call(load_staged_rounded_scene,self.scene_port,reload,reload,grant,self.image.font_layout,retire)
        bus = p.sim_call(self.arbiter,0,self.idle,out.command,0)
        self.scene_port = bus.scene
        if self.was_ready and not out.assets.ready and self.first_withdrawal is None:
            self.first_withdrawal = self.cycles
        if out.assets.ready and not self.was_ready:
            self.first_ready = self.cycles
        self.was_ready = bool(out.assets.ready)
        for kind, records in self.writes.items():
            if getattr(out.assets,kind+'_write'):
                self.assertFalse(out.assets.ready)
                self.assertTrue(grant)
                self.assertFalse(bus.busy)
                records.append((int(out.assets.index),int(out.assets.data)))
        return out,bus

    def finish(self, **kwargs):
        for _ in range(100000):
            out,bus = self.tick(**kwargs)
            if not (out.busy or bus.busy):
                return out
        self.fail('staged submission did not retire')

    def check_writes(self, image):
        expected = dict(palette=image.palette, edge=image.entrants+(0,)*(512-len(image.entrants)),
            text=image.texts+(0,)*(64-len(image.texts)), curve=image.deltas+(0,)*(4096-len(image.deltas)),
            codepoint=image.codepoints)
        for kind, values in expected.items():
            self.assertEqual(self.writes[kind],list(enumerate(values)),kind)

    def reset_records(self):
        self.reads.clear()
        for records in self.writes.values():
            records.clear()
        self.first_withdrawal = None
        self.first_ready = None

    def test_single_flash_pass_and_maximum_length_vbi_commit(self):
        out = self.finish()
        self.assertTrue(out.assets.ready and not out.error)
        self.check_writes(self.image)
        self.assertEqual(sum(n for _,_,n in self.reads),len(self.files[1]))
        self.reset_records()
        # Stress every physical staging address used by RDC2. The unused
        # Unicode tail is legal wire-format data, not a rendered text object.
        new = replace(self.image,codepoints=tuple(0x10000+i for i in range(4095)))
        self.files[1] = new.to_bytes()
        self.assertEqual(len(self.files[1]),RDC2_MAX_LENGTH)
        self.tick(reload=1,grant=0)
        # Ingestion and RAM validation both finish with old assets available.
        for _ in range(2*RDC2_MAX_LENGTH+300):
            out,bus = self.tick(grant=0)
            self.assertTrue(out.assets.ready and out.busy and not out.error)
            self.assertFalse(any(self.writes.values()))
        self.assertFalse(bus.busy)
        self.assertEqual(sum(n for _,_,n in self.reads),RDC2_MAX_LENGTH)
        self.tick(retire=1,grant=0)
        for _ in range(10):
            out,_ = self.tick(grant=0)
            self.assertFalse(out.assets.ready or out.error)
            self.assertFalse(any(self.writes.values()))
        start = self.cycles
        out = self.finish(grant=1)
        self.assertTrue(out.assets.ready and not out.error)
        self.check_writes(new)
        clocks = self.first_ready-start
        print(f'Maximum-length RDC2 replay: {clocks} renderer clocks from exclusive grant to ready',flush=True)
        self.assertLess(clocks,PASS_CLOCK_LIMIT)
        self.assertEqual(sum(n for _,_,n in self.reads),RDC2_MAX_LENGTH)

    def test_noop_and_bad_candidate_keep_old_scene(self):
        self.assertTrue(self.finish().assets.ready)
        self.reset_records()
        self.tick(reload=1)
        out = self.finish(retire=1)
        self.assertTrue(out.assets.ready and not out.error)
        self.assertEqual(self.reads,[])
        self.assertFalse(any(self.writes.values()))
        bad = bytearray(self.files[1]);bad[0x100] ^= 1
        self.files[1] = bytes(bad)
        self.tick(reload=1)
        out = self.finish(retire=1)
        self.assertTrue(out.assets.ready and out.error)
        self.assertIsNone(self.first_withdrawal)
        self.assertFalse(any(self.writes.values()))

    def test_ram_consumer_rejects_wrong_response_address_before_copy(self):
        p.sim_reset()
        response = p.sim_zero(scene_ram_response_t)
        out = p.sim_call(commit_ram_scene,response,1,len(self.files[1]),0,0,self.image.font_layout)
        for _ in range(20):
            out = p.sim_call(commit_ram_scene,response,0,len(self.files[1]),0,0,self.image.font_layout)
            if out.done:
                break
            if out.read:
                response = scene_ram_response_t(valid=1,address=int(out.address)^1,data=0)
        self.assertTrue(out.done and out.error)
        self.assertFalse(out.assets.ready or out.assets.palette_write or out.assets.edge_write or out.assets.text_write or out.assets.curve_write or out.assets.codepoint_write)
