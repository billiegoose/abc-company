"""Host-only RFV2 BRAM lane acceptance regressions."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from implementation import acceptance, check_rfv2_font_mapping


class FontMappingTests(unittest.TestCase):
    @staticmethod
    def mapped(data, parity, read_data=32, read_parity=4):
        def lanes(n, width):
            return list(range(2, n+2)) + ['0']*(width-n)
        return {'cells': {'font_v2_memory_clock.test': {
            'type': 'RAMB36E1',
            'parameters': {k: format(v, 'b') for k, v in {
                'READ_WIDTH_A': 36, 'READ_WIDTH_B': 36,
                'WRITE_WIDTH_A': 36, 'WRITE_WIDTH_B': 0}.items()},
            'connections': {
                'DIADI': lanes(data,32), 'DIPADIP': lanes(parity,4),
                'DOADO': lanes(read_data,32), 'DOPADOP': lanes(read_parity,4),
                'DOBDO': lanes(read_data,32), 'DOPBDOP': lanes(read_parity,4),
            },
        }}}

    def test_standard_accepts_exact_write_width_with_full_read_outputs(self):
        evidence = check_rfv2_font_mapping(self.mapped(29,3),32)
        self.assertEqual(evidence['logical_width'],32)
        self.assertEqual(evidence['connected_lanes']['DIPADIP'],3)

    def test_standard_rejects_packed_and_incorrect_write_counts(self):
        for data, parity in ((32,4),(30,3),(28,3)):
            with self.subTest(data=data,parity=parity), self.assertRaises(acceptance.TimingError):
                check_rfv2_font_mapping(self.mapped(data,parity),32)

    def test_packed_requires_full_write_and_parity_lanes(self):
        self.assertEqual(check_rfv2_font_mapping(self.mapped(32,4),36)['logical_width'],36)
        with self.assertRaises(acceptance.TimingError):
            check_rfv2_font_mapping(self.mapped(29,3),36)

    def test_both_require_sufficient_read_connections(self):
        for width, data, parity in ((32,29,3),(36,32,4)):
            with self.subTest(width=width), self.assertRaises(acceptance.TimingError):
                check_rfv2_font_mapping(self.mapped(data,parity,27,4),width)
