"""Host-only checks for safe flake registry evaluation."""
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nix_targets import check_flake_registry
from recipes import RecipeError


class RegistryCheckTests(unittest.TestCase):
    def test_offline_git_backed_evaluation(self):
        expected = {'examples/blink': {'id': 'examples/blink'}}
        with patch('nix_targets.subprocess.run', return_value=subprocess.CompletedProcess([], 0, json.dumps(expected), '')) as run:
            self.assertEqual(check_flake_registry(Path('/workspace'), expected), expected)
        args = run.call_args.args[0]
        self.assertIn('--offline', args)
        self.assertIn('--read-only', args)
        self.assertEqual(args[-1], '.#fpgaTargets')
        self.assertFalse(any(a.startswith('path:') for a in args))
        self.assertEqual(run.call_args.kwargs['cwd'], Path('/workspace'))
        self.assertTrue(run.call_args.kwargs['check'])
        self.assertEqual(run.call_args.kwargs['timeout'], 60)

    def test_registry_mismatch_fails(self):
        with patch('nix_targets.subprocess.run', return_value=subprocess.CompletedProcess([], 0, '{}', '')):
            with self.assertRaisesRegex(RecipeError, 'differs'):
                check_flake_registry(Path('/workspace'), {'examples/blink': {}})

    def test_missing_git_file_diagnostic(self):
        error = subprocess.CalledProcessError(1, ['nix'], stderr='path does not exist')
        with patch('nix_targets.subprocess.run', side_effect=error):
            with self.assertRaisesRegex(RecipeError, 'git add -N'):
                check_flake_registry(Path('/workspace'), {})

    def test_timeout_is_reported(self):
        with patch('nix_targets.subprocess.run', side_effect=subprocess.TimeoutExpired(['nix'], 60)):
            with self.assertRaisesRegex(RecipeError, 'evaluation failed'):
                check_flake_registry(Path('/workspace'), {})
