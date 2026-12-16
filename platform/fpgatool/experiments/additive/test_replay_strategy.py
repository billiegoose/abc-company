"""Fail-closed controls for the historical strategy's identity boundary."""
import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from pathlib import Path

from replay_strategy import canonical_hash, validate_full_admission, validate_graph, verify_file


class StrategyTests(unittest.TestCase):
    def setUp(self):
        self.graph = {'execution': 'replay-only', 'fallback': None, 'stages': {}}
        parent = None
        for prefix in ('A', 'AB', 'ABC'):
            manifest = {'prefix': prefix, 'implementation': {'sha256': prefix * 16},
                        'parentManifestSha256': None if parent is None else parent['manifestSha256'],
                        'parentImplementationSha256': None if parent is None else parent['manifest']['implementation']['sha256'],
                        'attachmentGrants': ['reserved-branch'], 'protectedSites': ['reserved-site'],
                        'configurationOwnership': 'tile-and-pip-masks'}
            parent = {'manifest': manifest, 'manifestSha256': canonical_hash(manifest),
                      'dependencies': [] if prefix == 'A' else [prefix[:-1]]}
            self.graph['stages'][prefix] = parent
        self.expected = {'vivado': self.graph}

    def test_baseline(self):
        validate_graph(self.graph, self.expected, 'vivado')

    def test_rehashed_mutations(self):
        for key, value in [('parentManifestSha256', 'wrong'), ('parentImplementationSha256', 'wrong'),
                           ('attachmentGrants', ['undeclared-branch']), ('protectedSites', []),
                           ('configurationOwnership', 'unprotected')]:
            with self.subTest(key=key):
                altered = copy.deepcopy(self.graph)
                stage = altered['stages']['ABC']
                stage['manifest'][key] = value
                stage['manifestSha256'] = canonical_hash(stage['manifest'])
                with self.assertRaisesRegex(ValueError, 'Graph differs'):
                    validate_graph(altered, self.expected, 'vivado')

    def test_wrong_immediate_predecessor_even_with_self_consistent_graph(self):
        altered = copy.deepcopy(self.graph)
        stage = altered['stages']['ABC']
        stage['manifest']['parentManifestSha256'] = altered['stages']['A']['manifestSha256']
        stage['manifestSha256'] = canonical_hash(stage['manifest'])
        with self.assertRaisesRegex(ValueError, 'Parent manifest mismatch'):
            validate_graph(altered, {'vivado': altered}, 'vivado')

    def test_changed_checkpoint_and_alias(self):
        from hashlib import sha256
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            checkpoint = root / 'checkpoint'
            checkpoint.write_bytes(b'original')
            record = {'file': 'checkpoint', 'bytes': 8, 'sha256': sha256(b'original').hexdigest()}
            self.assertEqual(verify_file(root, record), checkpoint)
            checkpoint.write_bytes(b'modified')
            with self.assertRaisesRegex(ValueError, 'Changed evidence'):
                verify_file(root, record)
            checkpoint.unlink()
            with self.assertRaisesRegex(ValueError, 'Missing or aliased'):
                verify_file(root, record)
            other = root / 'other'
            other.write_bytes(b'original')
            checkpoint.symlink_to(other)
            with self.assertRaisesRegex(ValueError, 'Missing or aliased'):
                verify_file(root, record)

    def test_no_fallback(self):
        altered = copy.deepcopy(self.graph)
        altered['fallback'] = 'linked'
        with self.assertRaises(ValueError):
            validate_graph(altered, {'vivado': altered}, 'vivado')


class FullAdmissionTests(unittest.TestCase):
    def test_changed_shared_decoder_cannot_relabel_historical_replay(self):
        import replay_strategy as strategy
        import replay_warm as warm
        with patch.object(strategy, 'digest', return_value='changed'), patch.object(strategy, 'evaluate') as evaluate:
            with self.assertRaisesRegex(ValueError, 'original decoder lock'):
                strategy.pinned_decoder(Path('/unused'))
            with self.assertRaisesRegex(ValueError, 'original decoder lock'):
                warm.warm_audit(Path('/unused'), 'owner', 1)
            evaluate.assert_not_called()

    def test_exact_fresh_result_required(self):
        reviewed = {'strict_software_admission': 'passed', 'configuration': {'database_files_sha256': {'db': 'expected'}, 'transitions': {'AB': {'protected_changes': []}}}}
        validate_full_admission(copy.deepcopy(reviewed), reviewed)
        for fresh in ({}, {'strict_software_admission': 'passed'},
                      {'strict_software_admission': 'passed', 'configuration': {'database_files_sha256': {'db': 'other'}, 'transitions': {'AB': {'protected_changes': []}}}},
                      {'strict_software_admission': 'passed', 'configuration': {'database_files_sha256': {'db': 'expected'}, 'transitions': {'AB': {'protected_changes': ['changed']}}}}):
            with self.subTest(fresh=fresh), self.assertRaisesRegex(ValueError, 'Full admission'):
                validate_full_admission(fresh, reviewed)
        rejected = {'strict_software_admission': 'unresolved'}
        with self.assertRaisesRegex(ValueError, 'Full admission'):
            validate_full_admission(rejected, rejected)


class EvaluationTests(unittest.TestCase):
    def test_only_read_only_ordinary_module_evaluation(self):
        import replay_strategy as strategy
        for attribute in (strategy.GRAPH_ATTRIBUTE, strategy.DECODER_ATTRIBUTE):
            with self.subTest(attribute=attribute), patch.object(strategy, 'pinned_source', return_value=Path('/nix/store/pinned-source')), patch.object(strategy.subprocess, 'check_output', return_value=b'{}') as run:
                self.assertEqual(strategy.evaluate(attribute), {})
                command = run.call_args.args[0]
                for flag in ('--offline', '--read-only', '--impure', '--expr'):
                    self.assertIn(flag, command)
                self.assertEqual(command[command.index('eval-cache') + 1], 'false')
                self.assertNotIn('flakes', command)
                expression = command[-1]
                self.assertIn('builtins.toPath', expression)
                self.assertNotIn('getFlake', expression)
                self.assertNotIn('fetchTree', expression)
                self.assertNotIn('path:', expression)
                self.assertIn(str(strategy.REPO / 'nix'), expression)
                self.assertTrue(expression.endswith('in f.' + attribute))

    def test_missing_pinned_source_fails_without_evaluation(self):
        import replay_strategy as strategy
        with patch.object(strategy.subprocess, 'check_output', return_value='/nix/store/nonexistent-strict-additive-source\n') as run:
            with self.assertRaisesRegex(ValueError, 'Pinned source unavailable'):
                strategy.expected_graph()
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0][:2], ['nix-store', '--print-fixed-path'])

    def test_decoder_evaluation_cannot_precede_admission(self):
        import replay_warm as warm
        sys.path.insert(0, str(warm.REPO / 'platform/fpgatool'))
        import nix_execution
        admission = MagicMock()
        events = []
        admission.reservation.lock_scratch.return_value.__enter__.side_effect = lambda: events.append('lock')
        admission.begin.side_effect = lambda: events.append('begin')
        admission.check.side_effect = lambda *_: events.append('check')
        def reject(*_):
            events.append('evaluate')
            raise ValueError('probe stops at evaluation')
        with patch('replay_strategy.require_historical_decoder'), patch.object(nix_execution, 'Admission', return_value=admission), patch('storage_policy.require_no_unresolved_nix'), patch.object(warm, 'evaluate', side_effect=reject) as evaluate:
            admission.begin.side_effect = ValueError('admission denied')
            with self.assertRaisesRegex(ValueError, 'admission denied'):
                warm.warm_audit(Path('/unused'), 'owner', 1)
            evaluate.assert_not_called()
            events.clear()
            admission.begin.side_effect = lambda: events.append('begin')
            with self.assertRaisesRegex(ValueError, 'probe stops'):
                warm.warm_audit(Path('/unused'), 'owner', 1)
            self.assertEqual(events, ['lock', 'begin', 'check', 'evaluate'])

    @unittest.skipUnless(shutil.which('nix') and shutil.which('nix-store'), 'requires local Nix')
    def test_real_evaluation_does_not_copy_ignored_build_artifact(self):
        import replay_strategy as strategy
        try:
            strategy.evaluation_expression(strategy.REPO, strategy.DECODER_ATTRIBUTE)
        except ValueError as error:
            if 'Pinned source unavailable' in str(error):
                self.skipTest(str(error))
            raise
        # Create a unique ignored file, not a potentially huge build artifact.
        # Compare the store inventory around both real read-only projections.
        build = strategy.REPO / 'platform/fpgatool/build'
        created = not build.exists()
        build.mkdir(exist_ok=True)
        try:
            baseline = strategy.expected_graph()
            decoder = strategy.evaluate(strategy.DECODER_ATTRIBUTE)
            with tempfile.TemporaryDirectory(prefix='strict-replay-probe-', dir=build) as tmp:
                marker = Path(tmp) / 'unique-ignored-artifact.bin'
                marker.write_bytes(str(marker).encode())
                subprocess.run(['git', 'check-ignore', '-q', str(marker)], cwd=strategy.REPO, check=True)
                before = set(Path('/nix/store').iterdir())
                self.assertEqual(strategy.expected_graph(), baseline)
                self.assertEqual(strategy.evaluate(strategy.DECODER_ATTRIBUTE), decoder)
                self.assertEqual(set(Path('/nix/store').iterdir()) - before, set())
                self.assertEqual(marker.read_bytes(), str(marker).encode())
        finally:
            if created:
                build.rmdir()
