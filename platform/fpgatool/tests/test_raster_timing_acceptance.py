"""The named raster pack gate must enforce every declared timing role."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import implementation
import recipes

PROFILE = ROOT.parent.parent/'toolchains/fpgatool/toolchain/raster-engine'
SPEC = importlib.util.spec_from_file_location('raster_check_timing', PROFILE/'check_timing.py')
timing = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(timing)


class RasterTimingAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.required = dict(recipes.RASTER_CLOCKS)
        self.report = {'fmax': {
            'clk_148p5': {'constraint': 148.500137, 'achieved': 183.72},
            'clk_74p25': {'constraint': 74.250069, 'achieved': 84.58},
            'arbitrary.generated.bridge_42.drck': {'constraint': 12, 'achieved': 318.97},
            'arbitrary.generated.bridge_42.update': {'constraint': 12, 'achieved': 1043.84},
        }}

    def check(self):
        return timing.check_timing(self.report, '', self.required)

    def test_resolves_both_jtag_roles_without_pinning_hierarchy(self):
        matched = self.check()
        self.assertEqual(matched['jtag_drck'], 'arbitrary.generated.bridge_42.drck')
        self.assertEqual(matched['jtag_update'], 'arbitrary.generated.bridge_42.update')
        self.assertEqual(set(matched), set(self.required))
        clocks = self.report['fmax']
        for suffix in ('drck', 'update'):
            clocks[f'new.hierarchy.{suffix}'] = clocks.pop(f'arbitrary.generated.bridge_42.{suffix}')
        self.assertEqual(self.check()['jtag_drck'], 'new.hierarchy.drck')

    def test_each_missing_role_is_fatal(self):
        for role, name in self.check().items():
            with self.subTest(role=role):
                clock = self.report['fmax'].pop(name)
                # A different clock at the same frequency is not a match.
                self.report['fmax']['unrelated-clock'] = clock
                with self.assertRaisesRegex(timing.TimingError, f'{role}: expected exactly one match'):
                    self.check()
                self.report['fmax'][name] = self.report['fmax'].pop('unrelated-clock')

    def test_incorrect_constraints_and_failed_setup(self):
        for role, name in self.check().items():
            with self.subTest(role=role):
                clock = self.report['fmax'][name]
                constraint = clock['constraint']
                achieved = clock['achieved']
                clock['constraint'] = constraint / 2
                with self.assertRaisesRegex(timing.TimingError, f'Incorrect constraint for {role}'):
                    self.check()
                clock['constraint'] = constraint
                clock['achieved'] = constraint - 0.01
                with self.assertRaisesRegex(timing.TimingError, 'Failed setup constraint'):
                    self.check()
                clock['achieved'] = achieved

    def test_ambiguous_and_mismatched_jtag_bridges(self):
        clocks = self.report['fmax']
        for role, suffix in [('jtag_drck', 'drck'), ('jtag_update', 'update')]:
            with self.subTest(role=role):
                clocks[f'other.{suffix}'] = clocks[f'arbitrary.generated.bridge_42.{suffix}']
                with self.assertRaisesRegex(timing.TimingError, f'{role}: expected exactly one match, found 2'):
                    self.check()
                del clocks[f'other.{suffix}']
        clocks['other.update'] = clocks.pop('arbitrary.generated.bridge_42.update')
        with self.assertRaisesRegex(timing.TimingError, 'different bridges'):
            self.check()

    def test_additional_setup_hold_and_invalid_values_fail(self):
        clocks = self.report['fmax']
        clocks['extra'] = {'constraint': 100, 'achieved': 99}
        with self.assertRaisesRegex(timing.TimingError, 'Failed setup constraint: extra'):
            self.check()
        clocks['extra']['achieved'] = float('nan')
        with self.assertRaisesRegex(timing.TimingError, 'Invalid routed clock report'):
            self.check()
        del clocks['extra']
        with self.assertRaisesRegex(timing.TimingError, 'hold timing failed'):
            timing.check_timing(self.report, 'Warning: Hold/min time violation', self.required)
        with self.assertRaisesRegex(timing.TimingError, 'Duplicate JSON key'):
            json.loads('{"fmax":{},"fmax":{}}', object_pairs_hook=timing.unique_object)

    def test_legacy_experiments_keep_original_gate(self):
        clocks = {name: self.report['fmax'][name] for name in timing.LEGACY_CLOCKS}
        self.assertEqual(timing.check_timing({'fmax': clocks}, '', timing.LEGACY_CLOCKS),
                         {name: name for name in clocks})
        incomplete = dict(timing.LEGACY_CLOCKS, jtag_drck=12)
        with self.assertRaisesRegex(timing.TimingError, 'Unsupported raster clock contract'):
            timing.check_timing(self.report, '', incomplete)


if __name__ == '__main__':
    unittest.main()
