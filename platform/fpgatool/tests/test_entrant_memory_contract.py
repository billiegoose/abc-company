"""Entrant probe gates reject changes in BRAM geometry and physical pins."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]/'toolchains/fpgatool/toolchain/openxc7'))
from entrant_memory_contract import check


def memory(width=72):
    connections = dict(ADDRARDADDR=[1], ADDRBWRADDR=[1], CLKARDCLK=[2], CLKBWRCLK=[2],
                       ENARDEN=['1'], ENBWREN=['1'], WEBWE=[3]*7+['0'], DIPADIP=['0']*4,
                       DIPBDIP=['0']*4, CASCADEINA=['0'], CASCADEINB=['0'], DOPADOP=[4])
    directions = {name: 'output' if name == 'DOPADOP' else 'input' for name in connections}
    return dict(type='RAMB36E1', parameters=dict(RAM_MODE='SDP', READ_WIDTH_A=bin(width)[2:],
                READ_WIDTH_B='0', WRITE_WIDTH_A='0', WRITE_WIDTH_B=bin(width)[2:]),
                connections=connections, port_directions=directions)


class EntrantMemoryTests(unittest.TestCase):
    def setUp(self):
        self.top = dict(ports={'clk_100p0': {}}, cells={'ram': memory()})

    def test_wide_and_split(self):
        self.assertTrue(check(self.top, split=False)['verified_data_lanes'])
        self.top['cells'] = {'low': memory(36), 'high': memory(36)}
        self.assertTrue(check(self.top, split=True)['verified_data_lanes'])
        with self.assertRaises(ValueError):
            check(self.top, split=False)

    def test_reject_incorrect_pins(self):
        for port, bits in [('ADDRBWRADDR', [9]), ('CLKBWRCLK', [9]), ('ENBWREN', ['0']),
                           ('WEBWE', [3]*8), ('DIPADIP', [9]), ('CASCADEINA', [9])]:
            with self.subTest(port=port), self.assertRaises(ValueError):
                top = copy.deepcopy(self.top)
                top['cells']['ram']['connections'][port] = bits
                check(top, split=False)

    def test_reject_consumed_parity_output(self):
        self.top['cells']['sink'] = dict(type='LUT1', connections={'I0': [4]}, port_directions={'I0': 'input'})
        with self.assertRaisesRegex(ValueError, 'parity outputs'):
            check(self.top, split=False)

    def test_reject_mmcm_and_bad_split_geometry(self):
        self.top['cells']['clock'] = dict(type='MMCME2_ADV')
        with self.assertRaisesRegex(ValueError, 'board clock'):
            check(self.top, split=False)
        self.top['cells'] = {'low': memory(36), 'high': memory(72)}
        with self.assertRaisesRegex(ValueError, 'widths'):
            check(self.top, split=True)
