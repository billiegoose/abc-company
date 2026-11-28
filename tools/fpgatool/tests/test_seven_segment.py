"""Check reusable display glyphs, scan timing, and Basys 3 pin polarity."""

import unittest

import pypeline as p

from fpgatool_board.basys3 import seven_segment as pins
from fpgatool_board.basys3 import seven_segment_display as display
from hardware.seven_segment_glyphs import ascii_to_segments, bcd_to_segments, hex_to_segments
from hardware.seven_segment_scan import make_digit_scanner


@p.hw_func
def read_pins() -> p.uint12_t:
    return p.concat(pins.DP, pins.CG, pins.CF, pins.CE, pins.CD,
                    pins.CC, pins.CB, pins.CA, pins.AN3, pins.AN2,
                    pins.AN1, pins.AN0)


class SevenSegmentTests(unittest.TestCase):
    def setUp(self):
        p.sim_reset()

    def test_hex_bcd_and_ascii_glyphs(self):
        expected = (0x3f, 0x06, 0x5b, 0x4f, 0x66, 0x6d, 0x7d, 0x07,
                    0x7f, 0x6f, 0x77, 0x7c, 0x39, 0x5e, 0x79, 0x71)
        for digit, pattern in enumerate(expected):
            self.assertEqual(int(p.sim_call(hex_to_segments, p.uint4_t(digit))), pattern)
            self.assertEqual(int(p.sim_call(bcd_to_segments, p.uint4_t(digit))),
                             pattern if digit < 10 else 0)
            for ch in {f'{digit:x}', f'{digit:X}'}:
                self.assertEqual(int(p.sim_call(ascii_to_segments, p.uint8_t(ord(ch)))), pattern)
        for byte, pattern in ((ord('-'), 0x40), (ord('?'), 0x53), (ord('z'), 0x5b),
                              (ord(' '), 0), (9, 0), (10, 0), (13, 0), (255, 0)):
            self.assertEqual(int(p.sim_call(ascii_to_segments, p.uint8_t(byte))), pattern)

    def test_scanner_dwells_and_wraps(self):
        for initial_count in (0, 1):
            with self.subTest(initial_count=initial_count):
                p.sim_reset()
                scan_digit = make_digit_scanner(dwell_bits=2, initial_count=initial_count)
                expected = [(count % 16) // 4 for count in range(initial_count, initial_count + 20)]
                self.assertEqual([int(p.sim_call(scan_digit)) for _ in expected], expected)

    def test_pin_wrapper_decodes_each_digit_and_inverts_each_output(self):
        for digit in range(4):
            for segment in range(7):
                segments = 1 << segment
                decimal = segment % 2
                p.sim_call(display.drive, p.uint7_t(segments), p.uint1_t(decimal), p.uint2_t(digit))
                expected = ((1 - decimal) << 11) | ((0x7f ^ segments) << 4) | (0xf ^ (1 << digit))
                self.assertEqual(int(p.sim_call(read_pins)), expected)
        p.sim_call(display.drive_mask, p.uint7_t(0), p.uint1_t(0), p.uint4_t(0))
        self.assertEqual(int(p.sim_call(read_pins)), 0xfff)
