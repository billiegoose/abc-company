"""Exclusive publication of a validated packed font image."""
import unittest
import pypeline as p
from hardware.font_v2.types import packed_font_config_t
from fpga.font_ram_commit import commit_font_ram, font_ram_response_t
from tests.python.test_hardware import HardwareTests as _Base


class FontRamCommitTests(unittest.TestCase):
    def setUp(self):
        _Base.setUp(self)
        self.response = p.sim_zero(font_ram_response_t)
        self.config = p.sim_zero(packed_font_config_t)
        self.active = [0] * 1024
        self.stage = [(i * 0x1020305 + 0x987654321) & ((1 << 36)-1) for i in range(1024)]
        self.writes = []

    def tick(self, submit=0, layout=123, retire=0, grant=0, clear=0):
        out = p.sim_call(commit_font_ram, submit, self.config, layout,
                         self.response, retire, grant, clear)
        self.response = font_ram_response_t(valid=out.read, address=out.read_address,
                                            data=self.stage[int(out.read_address)])
        if out.write:
            self.assertTrue(out.retiring)
            address = int(out.write_address)
            self.writes.append(address)
            self.active[address] = int(out.write_data)
        return out

    def finish(self):
        published = 0
        for _ in range(2100):
            out = self.tick(retire=1,grant=1)
            published += int(out.published)
            if not out.busy:
                self.assertEqual(published,1)
                return out
        self.fail('font replay did not finish')

    def boot(self):
        self.tick(submit=1)
        out = self.finish()
        self.assertTrue(out.ready)
        self.assertFalse(out.error)
        self.assertEqual(int(out.layout),123)
        self.assertEqual(self.writes,list(range(1024)))
        self.assertEqual(self.active,self.stage)

    def test_cold_boot_and_compatible_hot_replacement(self):
        self.boot()
        old = self.active.copy()
        self.stage = [v ^ 0x123456789 for v in self.stage]
        self.writes.clear()
        self.tick(submit=1)
        for _ in range(100):
            out = self.tick()
            self.assertTrue(out.ready and out.busy)
            self.assertFalse(out.retiring or out.read or out.write)
        self.tick(retire=1)
        for _ in range(20):
            out = self.tick()
            self.assertTrue(out.retiring)
            self.assertFalse(out.read or out.write)
        self.assertEqual(self.active,old)
        out = self.finish()
        self.assertTrue(out.ready and not out.error)
        self.assertEqual(self.writes,list(range(1024)))
        self.assertEqual(self.active,self.stage)

    def test_incompatible_candidate_never_retires(self):
        self.boot()
        old = self.active.copy()
        self.writes.clear()
        self.tick(submit=1,layout=456)
        for _ in range(8):
            out = self.tick(retire=1,grant=1)
            self.assertTrue(out.ready and out.error)
            self.assertFalse(out.busy or out.retiring or out.write)
            self.assertEqual(int(out.layout),123)
        self.assertEqual(self.active,old)
        self.assertEqual(self.writes,[])

    def test_wrong_response_address_fails_closed(self):
        self.boot()
        self.tick(submit=1)
        for _ in range(10):
            out = self.tick(retire=1,grant=1)
            if out.read:
                break
        self.assertTrue(out.read)
        self.response = font_ram_response_t(valid=1,address=999,data=1)
        self.tick(grant=1)
        out = self.tick(grant=1)
        self.assertTrue(out.error)
        self.assertFalse(out.ready or out.busy or out.write)

    def test_missing_response_fails_closed(self):
        self.boot()
        self.tick(submit=1)
        for _ in range(2100):
            self.response = p.sim_zero(font_ram_response_t)
            out = self.tick(retire=1,grant=1)
        self.assertTrue(out.error)
        self.assertFalse(out.ready or out.busy)
