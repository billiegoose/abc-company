"""Exercise single-port entrant RAM population, verification and ownership."""
import unittest
import pypeline as p
from fpga.demand_loader import demand_load_t
from fpga.demand_entrant_boot import make_entrant_flash_boot
from tests.python.test_hardware import HardwareTests as _Base


class EntrantBootHardwareTests(unittest.TestCase):
    def setUp(self):
        _Base.setUp(self)
        self.words = (0,1,0x123456789abcde,0xffffffffffffff)
        self.boot = make_entrant_flash_boot(self.words)
        self.idle = p.sim_zero(demand_load_t)

    def tick(self,address=0,read=0,competing=0,**fields):
        return p.sim_call(self.boot,self.idle._replace(**fields),address,read,competing)

    def populate(self,corrupt=False):
        for i,word in enumerate(self.words + (0,)*(512-len(self.words))):
            self.assertFalse(self.tick().valid)
            out = self.tick(index=i,data=word ^ ((1 << 55) if corrupt and i==2 else 0),edge_write=1)
            self.assertFalse(out.valid or out.ready or out.error)

    def verify(self):
        for cycle in range(520):
            out = self.tick(ready=1,edge_count=len(self.words))
            if out.ready or out.error:
                return cycle,out
            self.assertFalse(out.valid)
        self.fail('entrant verification did not retire')

    def test_ordered_population_full_depth_readback_and_renderer_reads(self):
        self.populate()
        cycle,out = self.verify()
        self.assertGreaterEqual(cycle,512)
        self.assertTrue(out.ready)
        self.assertFalse(out.error)
        addresses = (0,1,2,3,4,511,0)
        for i,address in enumerate(addresses):
            out = self.tick(address=address,read=1,ready=1,edge_count=len(self.words))
            if i:
                prior = addresses[i-1]
                self.assertTrue(out.valid)
                self.assertEqual(out.address,prior)
                self.assertEqual(out.data,self.words[prior] if prior<len(self.words) else 0)
        self.tick(edge_write=1,index=0,data=0)
        self.assertTrue(self.tick().error)

    def test_split_banks_preserve_every_bit_at_every_address(self):
        import random
        rng = random.Random(560512)
        self.words = tuple(rng.getrandbits(56) for _ in range(512))
        self.boot = make_entrant_flash_boot(self.words)
        self.populate()
        _, out = self.verify()
        self.assertTrue(out.ready)
        self.assertFalse(out.error)
        addresses = list(range(511,-1,-1)) + [0]
        for i, address in enumerate(addresses):
            out = self.tick(address=address,read=1,ready=1,edge_count=512)
            self.assertFalse(out.error)
            if i:
                self.assertTrue(out.valid)
                self.assertEqual(out.address,addresses[i-1])
                self.assertEqual(out.data,self.words[addresses[i-1]])

    def test_runtime_split_memory_matches_read_first_interface(self):
        import random
        from fpga.demand_entrant_boot import make_runtime_entrant_ram
        from fpga.geometry_memory import make_data_ram
        from fpga.endpoint_sort import uint56_t
        rng = random.Random(560518)
        split = make_runtime_entrant_ram()
        reference, _ = make_data_ram(uint56_t,512,ports=('rw',))

        def tick(address, data=0, write=0, valid=1):
            fields = dict(addr=address,wr_data=data,wr_en=write,valid=valid)
            actual = p.sim_call(split,split.p0_in_t(**fields)).p0
            expected = p.sim_call(reference,reference.p0_in_t(**fields)).p0
            self.assertEqual(actual.valid,expected.valid)
            if expected.valid:
                self.assertEqual(actual,expected)

        for generation in range(3):
            for address in range(512):
                tick(address,rng.getrandbits(56),1)
                if address % 17 == 0:
                    tick(address,rng.getrandbits(56),0,0)
            for address in reversed(range(512)):
                tick(address)
            tick(0,valid=0)
        for cycle in range(1024):
            tick(rng.randrange(512),rng.getrandbits(56),rng.randrange(2),rng.randrange(2))
        tick(0,valid=0)

    def test_corrupted_high_byte_rejected(self):
        self.populate(corrupt=True)
        _,out = self.verify()
        self.assertTrue(out.error)
        self.assertFalse(out.ready)

    def test_incomplete_copy_rejected(self):
        _,out = self.verify()
        self.assertTrue(out.error)

    def test_wrong_published_count_rejected(self):
        self.populate()
        self.tick(ready=1,edge_count=3)
        self.assertTrue(self.tick().error)

    def test_full_index_cannot_alias(self):
        self.tick(index=512,data=1,edge_write=1)
        self.assertTrue(self.tick().error)

    def test_oversized_record_cannot_truncate(self):
        self.tick(index=0,data=1<<56,edge_write=1)
        self.assertTrue(self.tick().error)

    def test_competing_write_rejected(self):
        self.tick(competing=1)
        self.assertTrue(self.tick().error)

    def test_loader_error_terminal(self):
        self.tick(error=1)
        self.assertTrue(self.tick().error)

    def test_logical_records_without_physical_padding_are_incomplete(self):
        for i,word in enumerate(self.words):
            self.tick(index=i,data=word,edge_write=1)
        self.tick(ready=1,edge_count=len(self.words))
        self.assertTrue(self.tick().error)

    def test_nonzero_padding_rejected(self):
        for i,word in enumerate(self.words):
            self.tick(index=i,data=word,edge_write=1)
        self.tick(index=len(self.words),data=1,edge_write=1)
        self.assertTrue(self.tick().error)

    def test_excess_physical_record_rejected(self):
        self.populate()
        self.tick(index=512,data=0,edge_write=1)
        self.assertTrue(self.tick().error)

    def test_data_mismatch_reports_first_bad_address(self):
        self.populate(corrupt=True)
        _,out = self.verify()
        self.assertEqual(out.fault_code,0x7002)
        self.tick(competing=1)
        self.assertEqual(self.tick().fault_code,0x7002)

    def test_out_of_order_write_reports_full_index(self):
        self.tick(index=512,data=1,edge_write=1)
        self.assertEqual(self.tick().fault_code,0x2200)

    def test_invalid_width_reports_record(self):
        self.tick(index=0,data=1<<56,edge_write=1)
        self.assertEqual(self.tick().fault_code,0x3000)

    def test_incomplete_copy_reports_physical_count(self):
        self.tick(index=0,data=self.words[0],edge_write=1)
        self.tick(ready=1,edge_count=len(self.words))
        self.assertEqual(self.tick().fault_code,0x4001)

    def test_first_word_literal_diagnostic_distinguishes_bad_input(self):
        self.words = (0x02d05202498cbe,1)
        self.boot = make_entrant_flash_boot(self.words)
        for i,word in enumerate(self.words+(0,)*510):
            self.tick(index=i,data=0 if i==0 else word,edge_write=1)
        _,out = self.verify()
        self.assertTrue(out.error)
        self.assertEqual(out.fault_code,0x7A0D)


class EntrantAssetHardwareTests(unittest.TestCase):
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
        self.words = tuple(self.image.entrants)
        self.assertTrue(0<len(self.words)<512)
        self.boot = make_entrant_flash_boot(self.words)
        self.font_layout = font_layout_signature(self.font)
        self.writes = []

    def tick(self,grant=1,address=0,read=0):
        out = p.sim_call(self.loader,self.scene_port,0,0,grant,self.font_layout)
        bus = p.sim_call(self.arbiter,0,self.idle_command,out.command,0)
        self.scene_port = bus.scene
        a = out.assets
        if a.edge_write:
            self.assertFalse(a.ready)
            self.writes.append((int(a.index),int(a.data)))
        verified = p.sim_call(self.boot,a,address,read,0)
        return out,bus,verified

    def finish(self):
        for _ in range(40000):
            out,bus,verified = self.tick()
            if (verified.ready or verified.error) and not (out.busy or bus.busy):
                return out,verified
        self.fail('entrant initialization did not retire')

    def test_production_loader_copies_all_physical_slots(self):
        for _ in range(len(self.files[1])+200):
            out,_,verified = self.tick(grant=0)
            self.assertFalse(out.error or verified.error or verified.ready)
        self.assertEqual(self.writes,[])
        out,verified = self.finish()
        self.assertTrue(out.assets.ready and verified.ready)
        self.assertFalse(out.error or verified.error)
        self.assertEqual(self.writes,list(enumerate(self.words+(0,)*(512-len(self.words)))))
        addresses=(0,len(self.words)-1,len(self.words),511,0)
        for i,address in enumerate(addresses):
            _,_,verified=self.tick(address=address,read=1)
            if i:
                prior=addresses[i-1]
                self.assertTrue(verified.valid)
                self.assertEqual(verified.address,prior)
                self.assertEqual(verified.data,self.words[prior] if prior<len(self.words) else 0)

    def test_bad_checksum_prevents_entrant_writes(self):
        bad=bytearray(self.files[1]); bad[0x100]^=1
        self.files[1]=bytes(bad)
        out,verified=self.finish()
        self.assertTrue(out.error and verified.error)
        self.assertFalse(out.assets.ready or verified.ready)
        self.assertEqual(self.writes,[])
