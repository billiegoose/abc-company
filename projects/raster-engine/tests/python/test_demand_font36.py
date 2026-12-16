"""Verify the packed font and its three-clock renderer against the RFV2 decoder."""
import random
import unittest

from fpga.demand_font36_image import pack_font
from fpga.font_v2 import load_font

try:
    import pypeline as p
except ImportError:
    p = None
else:
    from fpga.demand_font36 import make_packed_reader


class PackedFontTests(unittest.TestCase):
    def test_packed_asset_and_kerning_fit_one_bram(self):
        original = load_font()
        font = pack_font(original)
        self.assertEqual(len(font.words), 852)
        self.assertTrue(all(0 <= word < 1 << 36 for word in font.words))
        self.assertEqual(font.words[font.kerning_base:font.patterns_base],
                         original.payload[original.header[8]:original.header[8]+128])


@unittest.skipIf(p is None, 'requires Pypeline')
class PackedGlyphTests(unittest.TestCase):
    def setUp(self):
        p.sim_reset()
        self.font = load_font()
        self.packed = pack_font(self.font)
        self.words = self.packed.words + (0,) * (1024-len(self.packed.words))
        self.reader = make_packed_reader(self.packed)
        self.text = [0] * 15
        self.text_data = self.a = self.b = 0

    def tick(self, y, first, end, *, start=0, stop=0, take=1):
        out = p.sim_call(self.reader, self.text_data, self.a, self.b,
                         y, first, end, 7, start, stop, take)
        index = int(out.text_address)
        self.text_data = self.text[index] if index < len(self.text) else 0
        if out.enable:
            self.a = self.words[int(out.font_address_a)]
            self.b = self.words[int(out.font_address_b)]
        return out

    def expected(self, y, first, end):
        result, history = [], []
        for index in range(first, end):
            cp = self.text[index]
            if cp < 32:
                continue
            glyph = self.font.mapping.get(cp, 0)
            origin = max((x + self.font.advance(previous, glyph, self.font.spacing)
                          for previous, x in history[-2:]), default=7)
            bits = self.font.rows[glyph][y] if y < 32 else 0
            width = (self.font.metadata[glyph] >> 26) & 31
            result.append((0, index, index+1, origin, bits, width))
            history.append((glyph, origin))
        result.append((2, end, end, 7, 0, 0))
        return result

    def check(self, y, first=0, stalls=False):
        end = len(self.text)
        expected = self.expected(y, first, end)
        self.tick(y, first, end, start=1)
        samples, cycles = [], []
        rng = random.Random(73)
        held = None
        for cycle in range(end * 13 + 100):
            take = not stalls or rng.randrange(4) == 0
            out = self.tick(y, first, end, take=int(take))
            row = out.row
            sample = tuple(int(getattr(row, field)) for field in
                           ('kind', 'index', 'after', 'origin', 'bits', 'width'))
            if held is not None:
                self.assertTrue(out.valid)
                self.assertEqual(sample, held)
            held = sample if out.valid and not take else None
            if out.valid and take:
                if row.kind == 2:
                    self.assertEqual(sample[:3], expected[-1][:3])
                    self.assertEqual(samples, expected[:-1])
                    return cycles
                samples.append(sample)
                cycles.append(cycle)
        self.fail('packed glyph pipeline did not finish')

    def test_dense_text_sustains_one_glyph_per_three_clocks(self):
        self.text = list(map(ord, ',<' * 192))
        cycles = self.check(13)
        self.assertEqual([b - a for a, b in zip(cycles, cycles[1:])], [3] * 383)

    def test_all_mapped_glyphs_and_fallback_pixels_across_rows(self):
        representatives = {glyph: cp for cp, glyph in self.font.mapping.items() if cp >= 32}
        self.text = list(representatives.values()) + [0x1f600, 0x25ff]
        self.assertEqual(len(representatives), len(self.font.metadata) - 1)
        for y in range(33):
            self.check(y)

    def test_stalls_controls_and_restart_discard_pending_work(self):
        self.text = list(map(ord, 'W\nAVATAR ─★€ {W}'))
        self.tick(13, 0, len(self.text), start=1)
        for _ in range(30):
            self.tick(13, 0, len(self.text), take=0)
        self.assertFalse(self.tick(13, 0, len(self.text), stop=1).valid)
        self.assertFalse(self.tick(13, 0, len(self.text)).valid)
        self.check(13, first=1, stalls=True)
        self.text = []
        self.check(2)

    def test_queued_spans_switch_cursor_without_a_bubble_and_keep_their_rows(self):
        from fpga.demand_font36 import packed_probe_config
        from hardware.font_v2.packed_renderer import packed_request_t, read_queued_glyph_row

        self.text = list(map(ord, 'AVAVA----,<,<,---'))
        requests = [packed_request_t(first=0, end=5, y=13, origin=7, span=0),
                    packed_request_t(first=9, end=14, y=20, origin=71, span=3)]
        config = packed_probe_config(self.packed)
        for stalled, next_cycle in ((False, 0), (True, 0), (False, 60)):
            p.sim_reset()
            sent = 0
            self.text_data = self.a = self.b = 0
            samples, clocks = [], []
            rng = random.Random(19)
            for cycle in range(130):
                req = requests[min(sent, 1)]
                take = int(not stalled or rng.randrange(3) != 0)
                offer = sent == 0 or (sent == 1 and cycle >= next_cycle)
                out = p.sim_call(read_queued_glyph_row, config, self.text_data, self.a, self.b,
                                 req, int(offer), 0, take)
                if offer and out.request_ready:
                    sent += 1
                address = int(out.text_address)
                self.text_data = self.text[address] if address < len(self.text) else 0
                if out.enable:
                    self.a, self.b = self.words[int(out.font_address_a)], self.words[int(out.font_address_b)]
                if out.valid and take:
                    row = out.row
                    samples.append(tuple(map(int, (out.span, out.last, row.index, row.origin, row.bits))))
                    clocks.append(cycle)
            expected = []
            for req in requests:
                for _, index, _, x, bits, _ in self.expected(req.y, req.first, req.end)[:-1]:
                    expected.append((req.span, int(index+1 == req.end), index, x+req.origin-7, bits))
            self.assertEqual(samples, expected)
            if not stalled and next_cycle == 0:
                self.assertEqual([b-a for a, b in zip(clocks, clocks[1:])], [3]*9)

    def test_early_issue_does_not_move_or_block_the_solid_paint(self):
        from fpga.demand_font36 import packed_probe_config
        from fpga.demand_packed_x import execute_packed_x
        from fpga.demand_x import SOLID, TEXT, END, x_command_t

        config = packed_probe_config(self.packed)
        commands = [x_command_t(SOLID, 192, 1, 0, 0, 0, 0, 0, 0, 0, 0),
                    x_command_t(TEXT, 14, 8, 1, 0, 1, 14, 0, 13, 192, 0),
                    x_command_t(END, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)]
        sent, painted, reads = 0, 0, 0
        for cycle in range(100):
            command = commands[min(sent, 2)]
            out = p.sim_call(execute_packed_x, command, int(sent < len(commands)),
                             config, 1, ord('A'), self.a, self.b, 206, int(cycle == 0), 0, 1)
            if out.command_ready and sent < len(commands):
                sent += 1
            if out.font_enable:
                self.a, self.b = self.words[out.font_address_a], self.words[out.font_address_b]
                if painted < 192:
                    reads += 1
            if out.valid:
                self.assertEqual(out.x, painted)
                self.assertEqual(out.layer, 1 if painted < 192 else 8)
                painted += out.count
            if out.done:
                break
        self.assertGreater(reads, 6)
        self.assertEqual(painted, 206)
        self.assertTrue(out.done)
