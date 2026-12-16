"""First-fault diagnostics must not confuse causes with cascading errors."""
import unittest
from tests.python.test_hardware import AVAILABLE, HardwareTests as _Base

if AVAILABLE:
    import pypeline as p
    from hardware.fault_reporter import capture_first_fault
    from fpga.rounded_faults import choose_rounded_fault, pixel_first_fault


@unittest.skipUnless(AVAILABLE, 'requires pinned native runtime')
class RoundedFaultHardwareTests(unittest.TestCase):
    setUp = _Base.setUp

    def test_pixel_first_fault_is_sticky(self):
        def tick(deadline=0, fifo=0):
            result = p.sim_call(pixel_first_fault, deadline, fifo)
            return int(result.deadline), int(result.fifo)
        self.assertEqual(tick(), (0, 0))
        self.assertEqual(tick(fifo=1), (0, 0))
        self.assertEqual(tick(deadline=1), (0, 1))
        self.assertEqual(tick(), (0, 1))

    def test_simultaneous_pixel_faults_prefer_deadline(self):
        p.sim_call(pixel_first_fault, 1, 1)
        result = p.sim_call(pixel_first_fault, 0, 1)
        self.assertEqual((int(result.deadline), int(result.fifo)), (1, 0))

    def test_reporter_priority_and_persistence(self):
        def select(loader=0, renderer=0, deadline=0, fifo=0):
            return int(p.sim_call(choose_rounded_fault, loader, renderer, deadline, fifo))
        self.assertEqual(select(), 0)
        self.assertEqual(select(loader=1), 0x1000)
        self.assertEqual(select(fifo=1), 0x8000)
        self.assertEqual(select(deadline=1, fifo=1), 0x7000)
        self.assertEqual(select(renderer=0x3123, deadline=1, loader=1), 0x3123)
        for code in (0, 0x3123, 0x7000, 0x8000, 0):
            result = p.sim_call(capture_first_fault, int(code != 0), code)
        self.assertEqual((int(result.written), int(result.value)), (1, 0x3123))
