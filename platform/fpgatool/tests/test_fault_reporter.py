"""Exercise first-write priority and the active-low display scan."""

from pathlib import Path
import sys
import unittest

import pypeline as p

sys.path[:0] = [str(Path(__file__).resolve().parents[1].parent.parent / p) for p in ("hardware/python", "hardware/boards/basys3/python", "platform/fpgatool/examples")]
from hardware.fault_reporter import capture_first_fault, fault_reporter


class FaultReporterTests(unittest.TestCase):
    def setUp(self):
        p.sim_reset()

    def test_zero_is_a_write_and_back_to_back_writes_cannot_replace_it(self):
        def tick(enable, value):
            fault = p.sim_call(capture_first_fault, p.uint1_t(enable), p.uint16_t(value))
            return int(fault.written), int(fault.value)

        self.assertEqual(tick(0, 0xffff), (0, 0))
        self.assertEqual(tick(1, 0), (0, 0))
        self.assertEqual(tick(1, 0x1234), (1, 0))
        self.assertEqual(tick(0, 0xabcd), (1, 0))
        self.assertEqual(tick(1, 0xffff), (1, 0))
        self.assertEqual(tick(0, 0), (1, 0))

    def test_first_code_is_displayed_in_order_with_blanked_digit_boundaries(self):
        def tick(enable=0, value=0):
            pins = p.sim_call(fault_reporter, p.uint1_t(enable), p.uint16_t(value))
            return int(pins.anodes), int(pins.segments)

        self.assertEqual(tick(), (0xf, 0x7f))
        for _ in range(8):
            self.assertEqual(tick(value=0xabcd)[0], 0xf)
        self.assertEqual(tick(1, 0x0abf)[0], 0xf)
        self.assertEqual(tick(1, 0xabcd)[0], 0xf)

        # AN0 is the least significant digit. Check the stable glyph and the
        # blank cycles on each side of four boundaries, including wraparound.
        glyphs = [(0xe, 0x0e), (0xd, 0x03), (0xb, 0x08), (0x7, 0x40)]
        for digit, glyph in enumerate(glyphs):
            self.assertEqual(tick(), (0xf, glyph[1]))
            self.assertEqual(tick(), glyph)
            for _ in range((1 << 14) - 3):
                tick()
            self.assertEqual(tick(), (0xf, glyph[1]), f'digit {digit} must turn off')
        self.assertEqual(tick(), (0xf, glyphs[0][1]))
        self.assertEqual(tick(), glyphs[0])
