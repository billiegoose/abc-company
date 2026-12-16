"""Native controller tests; actual dual-clock storage is qualified in HDL."""
import unittest
import pypeline as p
from fpga.demand_loader import demand_load_t
from fpga.demand_palette_boot import palette_boot_writer, make_palette_boot_check
from tests.python.test_hardware import HardwareTests as _Base


class PaletteBootHardwareTests(unittest.TestCase):
    def setUp(self):
        _Base.setUp(self)
        self.idle = p.sim_zero(demand_load_t)
        self.words = tuple((i*173)^0x555 for i in range(64))
        self.words = tuple(w & 4095 for w in self.words)

    def tick(self, **fields):
        return p.sim_call(palette_boot_writer,self.idle._replace(**fields))

    def test_all_ordered_writes_and_terminal_publication(self):
        for i,w in enumerate(self.words):
            self.assertFalse(self.tick().write)
            out = self.tick(palette_write=1,index=i,data=w)
            self.assertTrue(out.write)
            self.assertEqual((out.address,out.data),(i,w))
            self.assertFalse(out.complete or out.error)
        self.tick(ready=1)
        self.assertTrue(self.tick(ready=1).complete)
        out = self.tick(palette_write=1,index=0,data=0,ready=1)
        self.assertFalse(out.write)
        out = self.tick()
        self.assertTrue(out.error)
        self.assertFalse(out.complete)

    def test_full_index_cannot_alias(self):
        self.assertFalse(self.tick(palette_write=1,index=64,data=1).write)
        self.assertTrue(self.tick().error)

    def test_oversized_data_cannot_truncate(self):
        self.assertFalse(self.tick(palette_write=1,index=0,data=4096).write)
        self.assertTrue(self.tick().error)

    def test_incomplete_copy_fails(self):
        self.tick(ready=1)
        self.assertTrue(self.tick().error)

    def test_loader_error_blocks_write(self):
        self.assertFalse(self.tick(error=1,palette_write=1,index=0,data=1).write)
        self.assertTrue(self.tick().error)

    def check(self, *, corrupt=None, missing=None, wrong_address=None):
        actor = make_palette_boot_check(self.words)
        valid = addr = data = 0
        requests = []
        for cycle in range(75):
            result = p.sim_call(actor,int(cycle>=3),valid,addr,data)
            valid = int(result.read)
            addr = int(result.address)
            data = self.words[addr]
            if valid:
                requests.append(addr)
                if addr == corrupt: data ^= 0x800
                if addr == missing: valid = 0
                if addr == wrong_address: addr ^= 1
            if result.ready or result.error:
                return result,requests
        self.fail('palette readback did not retire')

    def test_all_readback_addresses(self):
        out,requests = self.check()
        self.assertTrue(out.ready)
        self.assertFalse(out.error)
        self.assertEqual(requests,list(range(64)))

    def test_corrupted_color_rejected(self):
        out,_ = self.check(corrupt=37)
        self.assertTrue(out.error)
        self.assertFalse(out.ready)

    def test_missing_response_rejected(self):
        out,_ = self.check(missing=37)
        self.assertTrue(out.error)
        self.assertFalse(out.ready)

    def test_wrong_address_rejected(self):
        out,_ = self.check(wrong_address=37)
        self.assertTrue(out.error)
        self.assertFalse(out.ready)
