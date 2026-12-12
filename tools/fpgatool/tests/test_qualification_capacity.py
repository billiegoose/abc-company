"""Keep the HDL subprocess inside the caller's exact capacity reservation."""
import os
import json
from contextlib import nullcontext
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import qualification_checks as checks
from simulation import compiled


class QualificationCapacityTests(unittest.TestCase):
    def test_simulation_uses_unspent_lease_and_preserves_admission_margin(self):
        from nix_execution import WRITE_MARGIN
        from nix_developer import ADMISSION_CUSHION
        owner='a'*64
        record=dict(peak_bytes=10_000_000_000, additional_retained_bytes=9_000_000_000)
        for growth in (1_000_000_000, 9_000_000_000-WRITE_MARGIN-ADMISSION_CUSHION+1):
            admission=Mock(peak=WRITE_MARGIN)
            admission.check.return_value={'observed_growth_bytes':growth}
            admission.reservation.lock_scratch.return_value=nullcontext()
            with (self.subTest(growth=growth),
                  patch('storage_policy.read_capacity_owner',return_value=(json.dumps(record),owner)),
                  patch('storage_reclaim.prepare_admission',return_value=owner),
                  patch('storage_reclaim.reclaim_attempts'),
                  patch('nix_execution.Admission',return_value=admission)):
                if growth==1_000_000_000:
                    with compiled.operation(owner) as selected:
                        self.assertIs(selected,admission)
                        self.assertEqual(selected.peak,8_000_000_000-ADMISSION_CUSHION)
                    admission.begin.assert_called_once()
                else:
                    with self.assertRaisesRegex(ValueError,'unspent simulation capacity'):
                        with compiled.operation(owner):
                            self.fail('spent lease admitted')

    def test_execution_does_not_inherit_an_unrelated_lease(self):
        with tempfile.TemporaryDirectory() as root:
            with patch.dict(os.environ, {'FPGATOOL_CAPACITY_OWNER_SHA256': 'unrelated'}):
                with patch.object(checks.subprocess, 'run') as run:
                    checks.execute(['fixture'], root, Path(root)/'run.log')
            self.assertNotIn('FPGATOOL_CAPACITY_OWNER_SHA256', run.call_args.kwargs['env'])

    def test_execution_passes_only_the_selected_lease(self):
        owner = 'a'*64
        with tempfile.TemporaryDirectory() as root:
            with patch.dict(os.environ, {'FPGATOOL_CAPACITY_OWNER_SHA256': 'unrelated'}):
                with patch.object(checks.subprocess, 'run') as run:
                    checks.execute(['fixture'], root, Path(root)/'run.log', capacity_owner_sha256=owner)
            self.assertEqual(run.call_args.kwargs['env']['FPGATOOL_CAPACITY_OWNER_SHA256'], owner)

    def test_inherited_stale_lease_fails_before_starting_a_new_guard(self):
        with patch.dict(os.environ, {'FPGATOOL_CAPACITY_OWNER_SHA256': 'a'*64}):
            with patch('storage_policy.read_capacity_owner', side_effect=ValueError('changed lease')) as read:
                with patch('build_guard.build_guard') as guard:
                    with self.assertRaisesRegex(ValueError, 'changed lease'):
                        with compiled.operation():
                            self.fail('stale reservation admitted')
            read.assert_called_once_with('a'*64)
            guard.assert_not_called()

    def test_explicit_lease_takes_precedence_over_environment(self):
        with patch.dict(os.environ, {'FPGATOOL_CAPACITY_OWNER_SHA256': 'a'*64}):
            with patch('storage_policy.read_capacity_owner', side_effect=ValueError('explicit lease')) as read:
                with self.assertRaisesRegex(ValueError, 'explicit lease'):
                    with compiled.operation('b'*64):
                        self.fail('stale reservation admitted')
            read.assert_called_once_with('b'*64)
