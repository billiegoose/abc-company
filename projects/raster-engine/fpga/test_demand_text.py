"""Shared RFV2 streaming text execution against an independent layout model."""
import random
import unittest

from fpga.test_hardware import AVAILABLE
from fpga.font_v2 import load_font
from fpga.demand import line_glyphs

if AVAILABLE:
    import pypeline as p
    from fpga.demand_text import text_pixels
    from fpga.scene_font import font_config


@unittest.skipUnless(AVAILABLE, 'requires pinned native runtime')
class DemandTextHardwareTests(unittest.TestCase):
    def setUp(self):
        p.sim_reset()
        self.font = load_font()
        self.config = font_config(self.font)
        self.data = self.a = self.b = 0
        self.text = []
        self.row_y = 13
        self.width = 300
        self.first = 0

    def tick(self, start=0, stop=0, ready=1, take=1):
        out = p.sim_call(text_pixels, self.config, ready, self.data, self.a,
                         self.b, self.row_y, self.first, len(self.text),
                         self.width, start, stop, take)
        address = int(out.text_address)
        self.data = self.text[address] if address < len(self.text) else 0
        self.a = self.font.payload[int(out.font_address_a)]
        self.b = self.font.payload[int(out.font_address_b)]
        return out

    def expected(self):
        row = [0]*self.width
        for gid, origin, width in line_glyphs(self.text[self.first:], self.width, 0, self.font):
            bits = self.font.rows[gid][self.row_y] if self.row_y < 32 else 0
            for x in range(width):
                if 0 <= origin+x < self.width:
                    row[origin+x] |= (bits >> x) & 1
        return row

    def collect(self, stalls=False):
        self.tick(start=1)
        pixels, held = [], None
        rng = random.Random(302)
        for cycle in range(10000):
            take = int(not stalls or rng.randrange(3) != 0)
            out = self.tick(take=take)
            packet = tuple(int(getattr(out, name)) for name in ('x', 'bits', 'count'))
            if held is not None:
                self.assertTrue(out.valid)
                self.assertEqual(packet, held)
            held = packet if out.valid and not take else None
            self.assertFalse(out.error)
            if out.valid and take:
                self.assertEqual(out.x, len(pixels))
                self.assertTrue(1 <= out.count <= 8)
                pixels.extend((int(out.bits) >> x) & 1 for x in range(int(out.count)))
            if out.done:
                self.assertEqual(len(pixels), self.width)
                return pixels, int(out.next_index), cycle
        self.fail('shared text engine did not finish')

    def test_unicode_kerning_and_all_glyph_rows(self):
        self.text = list(map(ord, 'AVATAR Wii ▲─★ € 😀'))
        for y in (0, 9, 13, 26, 31, 35):
            self.row_y = y
            pixels, _, _ = self.collect()
            self.assertEqual(pixels, self.expected(), f'glyph row {y}')

    def test_backpressure_and_nonzero_pointer(self):
        self.text = list(map(ord, 'ignoredAB VAVV'))
        self.first = 7
        self.width = 107
        pixels, _, _ = self.collect(stalls=True)
        self.assertEqual(pixels, self.expected())

    def test_newline_wrap_and_empty_buffer_progress(self):
        self.text = list(map(ord, 'AV\nB'))
        pixels, following, _ = self.collect()
        self.assertEqual(pixels, self.expected())
        self.assertEqual(following, 3)
        self.width = 32
        self.text = list(map(ord, 'AVAVAVAV'))
        pixels, following, _ = self.collect()
        self.assertEqual(pixels, self.expected())
        self.assertTrue(0 < following < len(self.text))
        self.text = []
        pixels, following, _ = self.collect()
        self.assertEqual(pixels, [0]*self.width)
        self.assertEqual(following, 0)

    def test_narrow_span_clips_one_oversized_glyph_without_looping(self):
        self.width = 1
        self.text = list(map(ord, 'AB'))
        pixels, following, _ = self.collect()
        self.assertEqual(pixels, self.expected())
        self.assertEqual(following, 1)

    def test_abort_ready_drop_and_restart_flush_old_packets(self):
        self.text = list(map(ord, 'OLD'))
        self.tick(start=1)
        for _ in range(80):
            self.tick(take=0)
        self.assertFalse(self.tick(stop=1).valid)
        self.assertFalse(self.tick(ready=0).valid)
        self.text = list(map(ord, 'NEW'))
        pixels, _, _ = self.collect()
        self.assertEqual(pixels, self.expected())
