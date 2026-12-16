"""The two-lane directory scanner covers all slots at a five-clock interval."""
from pathlib import Path
import sys
import unittest
sys.path[:0] = [str(Path(__file__).resolve().parents[1].parent.parent / p) for p in ("hardware/python", "hardware/boards/basys3/python", "platform/fpgatool/examples")]
import pypeline as p
from hardware.font_v2.mapping import lookup_unicode_page_serial
from hardware.font_v2.types import font_v2_config_t


class SerialPageTests(unittest.TestCase):
    def test_all_eight_pages_missing_pages_and_held_results(self):
        p.sim_reset()
        config = font_v2_config_t(metadata_base=0, crop_base=0, rows_base=0,
            kerning_base=0, patterns_base=0, spacing=0, page_count=8,
            pages_a=[(i+1) | ((i*20) << 16) | ((i%2) << 26) for i in range(8)],
            pages_b=[(i+1) | (9 << 8) for i in range(8)])
        previous = None
        for page in list(range(8)) + [10, 0, 7]:
            cp = ((page+1) << 8) | 12
            p.sim_call(lookup_unicode_page_serial, cp, config, 1)
            for _ in range(4):
                out = p.sim_call(lookup_unicode_page_serial, 0, config, 0)
                if previous is not None:
                    self.assertEqual(tuple(out), previous)
            out = p.sim_call(lookup_unicode_page_serial, 0, config, 0)
            self.assertEqual(int(out.codepoint), cp)
            self.assertEqual(int(out.present), int(page < 8))
            self.assertEqual(int(out.map_address), page*20 + (12 if page%2 else 3) if page < 8 else 0)
            self.assertEqual(int(out.glyph_base), page+1 if page < 8 else 0)
            previous = tuple(out)
            for _ in range(3):
                self.assertEqual(tuple(p.sim_call(lookup_unicode_page_serial, 0, config, 0)), previous)

    def test_requests_every_five_clocks_and_disabled_slots(self):
        p.sim_reset()
        config = font_v2_config_t(metadata_base=0, crop_base=0, rows_base=0,
            kerning_base=0, patterns_base=0, spacing=0, page_count=7,
            pages_a=[i+1 for i in range(8)],
            pages_b=[(i+1) | (9 << 8) for i in range(8)])
        pending = None
        for page in list(range(8)) + [0]:
            out = p.sim_call(lookup_unicode_page_serial, ((page+1)<<8)|4, config, 1)
            if pending is not None:
                self.assertEqual(int(out.codepoint), ((pending+1)<<8)|4)
                self.assertEqual(int(out.present), int(pending < 7))
                self.assertEqual(int(out.glyph_base), pending+1 if pending < 7 else 0)
            for _ in range(4):
                p.sim_call(lookup_unicode_page_serial, 0, config, 0)
            pending = page
