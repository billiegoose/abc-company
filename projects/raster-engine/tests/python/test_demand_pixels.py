"""Packet row memory, synchronous prefetch, palette and video tag alignment."""
import unittest

from tests.python.test_hardware import AVAILABLE, HardwareTests as _Base

if AVAILABLE:
    import pypeline as p
    from fpga.demand_pixels import make_packet_scanout
    from fpga.loader import load_t
    from vga.types import vga_pos_t, vga_timing_signals_t


class DemandPixelHardwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not AVAILABLE:
            raise unittest.SkipTest('requires pinned native runtime')

    def setUp(self):
        _Base.setUp(self)

    def check(self, counts, terminal_packets=False):
        palette = tuple((i << 6) | i for i in range(64))
        reader = make_packet_scanout(palette, terminal_packets=terminal_packets)
        blank = p.sim_zero(load_t)
        ready = blank._replace(ready=1)
        expected = []
        def beam(x, y, active=0):
            return vga_timing_signals_t(pos=vga_pos_t(x=x, y=y), active=active,
                hsync=int(x % 13 == 0), vsync=int(y == 1124),
                start_of_frame=int(x == 0 and y == 0), end_of_frame=0)
        for i, count in enumerate(counts):
            bits = (i*37) & 255
            fg, bg = 1+i % 31, 32+i % 31
            expected.extend(fg if (bits >> x) & 1 else bg for x in range(count))
            length = count
            if terminal_packets:
                length = (count - 1) | (int(i == len(counts)-1) << 3)
            word = bits | (fg << 8) | (bg << 14) | (length << 20)
            p.sim_call(reader, beam(0, 1124), blank._replace(run_write=1, index=i), word)
        self.assertEqual(len(expected), 1920)
        # Enter the same horizontal-blank handoff used by the row scheduler.
        for x in range(1920, 2200):
            p.sim_call(reader, beam(x, 1124), ready, 0)
        samples = []
        for x in range(1923):
            sig = beam(x, 0, int(x < 1920))
            out = p.sim_call(reader, sig, ready, 0)
            self.assertFalse(out.underrun)
            if out.active:
                samples.append((int(out.layer), int(out.video.r)*256+int(out.video.g)*16+int(out.video.b)))
        self.assertEqual(samples, [(i, palette[i]) for i in expected])

    def test_eight_pixel_masks_and_palette_alignment(self):
        self.check([8]*240)

    def test_one_pixel_packets_sustain_scanout_and_mixed_widths(self):
        self.check([1]*64+[3, 5]*232)

    def test_terminal_packets_match_pixels_and_palette(self):
        self.check([1]*64+[3, 5]*232, terminal_packets=True)
