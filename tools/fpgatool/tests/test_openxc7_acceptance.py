"""Host-only fail-closed acceptance and clock resolution regressions."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'toolchain/openxc7'))
import acceptance as a


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.name = 'generated.main.clk'
        self.event = 'posedge ' + self.name
        self.report = {
            'fmax': {self.name: {'achieved': 125.0, 'constraint': 100.0}},
            'critical_paths': [{'from': self.event, 'to': self.event, 'path': [
                {'type': 'clk-to-q', 'delay': 0.35}, {'type': 'setup', 'delay': 0.1}]}],
            'detailed_net_timings': [{'net': 'data', 'event': self.event, 'endpoints': [
                {'event': self.event, 'delay': [1.0, 2.0]}]}],
            'utilization': {'SLICE_FFX': {'used': 12, 'available': 41600}},
        }
        self.log = ("Info: Routing complete.\n"
                    f"Info: Critical path report for clock '{self.name}' (posedge -> posedge):\n"
                    f"Info: Max frequency for clock '{self.name}': 125.00 MHz (PASS at 100.00 MHz)\n"
                    'Info: Program finished normally.\n')
        self.top = {'netnames': {'clk_100p0': {'bits': [2]}, 'intermediate': {'bits': [3]},
                                self.name: {'bits': [4]}, 'unrelated': {'bits': [5]}},
                    'cells': {'input': {'type': 'IBUF', 'connections': {'I': [2], 'O': [3]}},
                              'buffer': {'type': 'BUFG', 'connections': {'I': [3], 'O': [4]}}}}

    def check(self):
        a.check_setup(self.report, {'board': 100.0}, a.generic_clock_resolver(self.top))
        return a.check_route(self.report, self.log)

    def test_pass_and_clock_alias(self):
        self.assertEqual(self.check()['hold'], 'passed-modeled-paths')
        self.assertEqual(a.clock_aliases(self.top, 'clk_100p0'), {'clk_100p0', 'intermediate', self.name})

    def test_wrong_or_ambiguous_clock(self):
        clock = self.report['fmax'].pop(self.name)
        self.report['fmax']['unrelated'] = clock
        with self.assertRaisesRegex(a.TimingError, 'expected exactly one match'):
            self.check()
        self.report['fmax'][self.name] = clock
        self.report['fmax']['intermediate'] = clock
        with self.assertRaisesRegex(a.TimingError, 'expected exactly one match'):
            self.check()

    def test_setup_and_hold_failures(self):
        self.report['fmax'][self.name]['achieved'] = 99.0
        with self.assertRaisesRegex(a.TimingError, 'Failed setup'):
            self.check()
        self.report['fmax'][self.name]['achieved'] = 125.0
        self.log = self.log.replace('Info: Program finished', 'Info: 17 Hold/min time violations (showing 10 worst paths):\nInfo: Program finished')
        with self.assertRaisesRegex(a.TimingError, 'hold timing failed'):
            self.check()

    def test_incomplete_analysis_is_not_zero_hold(self):
        original = copy.deepcopy(self.report)
        for field in ('critical_paths', 'detailed_net_timings', 'fmax', 'utilization'):
            with self.subTest(field=field):
                self.report = copy.deepcopy(original)
                del self.report[field]
                with self.assertRaises(a.TimingError):
                    self.check()
        self.report = original
        self.log = self.log.replace('Info: Routing complete.\n', '')
        with self.assertRaisesRegex(a.TimingError, 'completed routing'):
            self.check()

    def test_report_log_mismatch_and_resources(self):
        self.report['fmax'][self.name]['achieved'] = 126.0
        with self.assertRaisesRegex(a.TimingError, 'report disagree'):
            self.check()
        self.report['fmax'][self.name]['achieved'] = 125.0
        self.report['utilization']['SLICE_FFX']['used'] = 50000
        with self.assertRaisesRegex(a.TimingError, 'resource capacity'):
            self.check()

    def test_clock_free_is_not_a_hold_pass(self):
        self.report.update(fmax={}, critical_paths=[], detailed_net_timings=[])
        self.log = 'Info: Routing complete.\nInfo: Program finished normally.\n'
        with self.assertRaisesRegex(a.TimingError, 'not analyzed'):
            a.check_route(self.report, self.log)
        verdict = a.check_route(self.report, self.log, clock_free=True)
        self.assertEqual(verdict['hold'], 'not-applicable')
        self.assertIsNone(verdict['hold_violations'])
        a.check_clock_free({'cells': {'lut': {'type': 'LUT2'}}})
        with self.assertRaisesRegex(a.TimingError, 'stateful'):
            a.check_clock_free({'cells': {'ff': {'type': 'FDRE'}}})

    def test_malformed_timing_records(self):
        original = copy.deepcopy(self.report)
        for malformed in ([float('nan'), 2.0], [3.0, 2.0], [True, 2.0], [1.0]):
            with self.subTest(malformed=malformed):
                self.report = copy.deepcopy(original)
                self.report['detailed_net_timings'][0]['endpoints'][0]['delay'] = malformed
                with self.assertRaisesRegex(a.TimingError, 'minimum/maximum endpoint delay'):
                    self.check()
        self.report = copy.deepcopy(original)
        self.report['critical_paths'][0]['path'][0]['delay'] = float('inf')
        with self.assertRaisesRegex(a.TimingError, 'critical path segment'):
            self.check()

    def test_actual_device_resource_capacity(self):
        top = {'cells': {str(i): {'type': 'RAMB36E1'} for i in range(50)}}
        self.assertEqual(a.check_basys3_resources(top)['bram18_equivalents']['used'], 100)
        top['extra'] = {'type': 'RAMB18E1'}
        top['cells']['extra'] = top.pop('extra')
        with self.assertRaisesRegex(a.TimingError, 'XC7A35T mapped resource capacity'):
            a.check_basys3_resources(top)

    def test_duplicate_and_device_identity(self):
        with self.assertRaisesRegex(a.TimingError, 'Duplicate JSON'):
            json.loads('{"fmax": {}, "fmax": {}}', object_pairs_hook=a.unique_object)
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)/'bad.bit'
            p.write_bytes(b'xc7a35tcpg236-1\xaa\x99\x55\x66')
            with self.assertRaisesRegex(a.TimingError, 'device identity'):
                a.check_device(p, 'xc7a35tcpg236-1')
