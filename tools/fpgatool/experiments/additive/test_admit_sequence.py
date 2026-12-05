from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from admit_sequence import timing_and_resources


TIMING = '''check_timing report
1. checking no_clock (0)
4. checking unconstrained_internal_endpoints (0)

1. checking no_clock (0)
------------------------
 There are 0 register/latch pins with no clock.

4. checking unconstrained_internal_endpoints (0)
------------------------------------------------
 There are 0 pins that are not constrained for maximum delay.
 There are 0 pins that are not constrained for maximum delay due to constant clock.

| Design Timing Summary
sys_clk 8.239 0.000 0 8 0.198 0.000 0 8
'''
DRC = '''Report DRC
1. REPORT SUMMARY
-----------------
 Design limits: <entire design considered>
 Ruledeck: default
 Max checks: <unlimited>
 Checks found: 1
+----------+----------+-------------+--------+
| Rule     | Severity | Description | Checks |
+----------+----------+-------------+--------+
| CFGBVS-1 | Warning  | Properties  | 1      |
+----------+----------+-------------+--------+

2. REPORT DETAILS
-----------------
CFGBVS-1#1 Warning
Properties
'''


class AdmissionTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / 'timing.rpt').write_text(TIMING)
        (self.root / 'drc.rpt').write_text(DRC)
        (self.root / 'route.rpt').write_text(
            '# of routable nets.....: 10\n# of fully routed nets.....: 10\n'
            '# of nets with routing errors.....: 0\n')
        (self.root / 'utilization.rpt').write_text(''.join(
            f'| {name} | {used} | 0 | 0 | {cap} |\n'
            for name, used, cap in [('Slice LUTs', 4, 20800), ('Slice Registers', 8, 41600),
                                   ('Block RAM Tile', 0, 50), ('DSPs', 0, 90)]))

    def test_valid_reports(self):
        result = timing_and_resources(self.root, 'ABC')
        self.assertTrue(result['passed'])
        self.assertEqual(result['drc']['Warning'], 1)

    def test_missing_and_inconsistent_drc(self):
        for report in ('', DRC.split('2. REPORT DETAILS')[0],
                       DRC.replace('Checks found: 1', 'Checks found: 2'),
                       DRC.replace('<unlimited>', '1')):
            with self.subTest(report=report):
                (self.root / 'drc.rpt').write_text(report)
                with self.assertRaises(ValueError):
                    timing_and_resources(self.root, 'ABC')

    def test_drc_error_and_critical_warning(self):
        for severity in ('Error', 'Critical Warning'):
            with self.subTest(severity=severity):
                (self.root / 'drc.rpt').write_text(DRC.replace('Warning', severity))
                self.assertFalse(timing_and_resources(self.root, 'ABC')['passed'])

    def test_missing_and_inconsistent_coverage(self):
        for report in (TIMING.replace('checking no_clock (0)', 'checking other (0)'),
                       TIMING.replace('checking no_clock (0)', 'checking no_clock (1)', 1),
                       TIMING.replace(' There are 0 register/latch pins with no clock.', ''),
                       TIMING.replace('check_timing report', 'missing')):
            with self.subTest(report=report):
                (self.root / 'timing.rpt').write_text(report)
                with self.assertRaises(ValueError):
                    timing_and_resources(self.root, 'ABC')

    def test_nonzero_internal_coverage(self):
        for name, detail in [('no_clock', 'register/latch pins with no clock'),
                             ('unconstrained_internal_endpoints', 'pins that are not constrained for maximum delay')]:
            with self.subTest(name=name):
                report = TIMING.replace(f'checking {name} (0)', f'checking {name} (1)')
                report = report.replace(f'There are 0 {detail}', f'There are 1 {detail}')
                (self.root / 'timing.rpt').write_text(report)
                self.assertFalse(timing_and_resources(self.root, 'ABC')['passed'])
