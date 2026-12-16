"""Clock-owned RAM grants require fresh drain acknowledgements and settling."""
from pathlib import Path
import sys
import unittest
sys.path[:0] = [str(Path(__file__).resolve().parents[1].parent.parent / p) for p in ("hardware/python", "hardware/boards/basys3/python", "platform/fpgatool/examples")]
import pypeline as p
from hardware.ram_ownership import make_ram_ownership


class RamOwnershipTests(unittest.TestCase):
    def setUp(self):
        p.sim_reset()
        self.control = make_ram_ownership()
        self.cpu_ack = self.gpu_ack = 0
        self.want = 0
        self.ready = 1
        self.previous = None
        self.cycles = 0
        self.switch_cycle = -1000
        for _ in range(5):
            self.tick()

    def tick(self):
        out = p.sim_call(self.control, self.want, self.cpu_ack, self.gpu_ack, self.ready, 1)
        self.assertFalse(out.computer_grant and out.display_grant)
        if self.previous is not None and out.select_display != self.previous.select_display:
            self.assertFalse(self.previous.computer_grant or self.previous.display_grant)
            self.assertFalse(out.computer_grant or out.display_grant)
            self.switch_cycle = self.cycles
        if out.computer_grant or out.display_grant:
            self.assertGreaterEqual(self.cycles-self.switch_cycle, self.control.settle_cycles)
        self.previous = out
        self.cycles += 1
        return out

    def wait(self, predicate):
        for _ in range(40):
            out = self.tick()
            if predicate(out):
                return out
        self.fail('ownership transition did not complete')

    def give_display(self):
        self.want = 1
        out = self.wait(lambda x: x.computer_release != self.cpu_ack)
        request = int(out.computer_release)
        for _ in range(12):
            out = self.tick()
            self.assertTrue(out.computer_grant)
            self.assertFalse(out.select_display)
        self.cpu_ack = request
        return self.wait(lambda x: x.display_grant)

    def give_computer(self):
        self.want = 0
        out = self.wait(lambda x: x.display_release != self.gpu_ack)
        request = int(out.display_release)
        for _ in range(12):
            out = self.tick()
            self.assertTrue(out.display_grant)
            self.assertTrue(out.select_display)
        self.gpu_ack = request
        return self.wait(lambda x: x.computer_grant)

    def test_repeated_handoffs_wait_for_both_owners_to_drain(self):
        for _ in range(6):
            self.assertTrue(self.give_display().select_display)
            self.assertFalse(self.give_computer().select_display)

    def test_immediate_reversal_cannot_use_a_stale_idle_acknowledgement(self):
        self.give_display()
        self.want = 0
        out = self.wait(lambda x: x.display_release != self.gpu_ack)
        for _ in range(20):
            self.assertFalse(self.tick().computer_grant)
        self.gpu_ack = int(out.display_release)
        self.wait(lambda x: x.computer_grant)

    def test_clock_loss_withdraws_grants_without_forcing_a_clock_switch(self):
        self.give_display()
        self.ready = 0
        out = self.wait(lambda x: x.fault)
        self.assertTrue(out.select_display)
        self.ready = 1
        for _ in range(20):
            out = self.tick()
            self.assertTrue(out.fault)
            self.assertFalse(out.computer_grant or out.display_grant)
            self.assertTrue(out.select_display)

    def test_startup_keeps_computer_ownership_until_display_clock_is_ready(self):
        p.sim_reset()
        self.previous = None
        self.ready = 0
        self.want = 1
        for startup_cycle in range(12):
            out = self.tick()
            if startup_cycle >= 3:
                self.assertTrue(out.computer_grant)
            self.assertFalse(out.select_display or out.fault)
        self.ready = 1
        self.wait(lambda x: x.computer_release != self.cpu_ack)

    def test_settling_uses_the_slower_input_clock(self):
        self.assertEqual(make_ram_ownership(100.0, 50.0).settle_cycles, 7)
        self.assertEqual(self.control.settle_cycles, 4)
        for rates in [(0, 100), (100, -1), (float('inf'), 100)]:
            with self.assertRaises(ValueError):
                make_ram_ownership(*rates)
