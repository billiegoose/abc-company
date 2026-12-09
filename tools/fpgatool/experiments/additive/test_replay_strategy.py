"""Fail-closed controls for the historical strategy's identity boundary."""
import copy
import tempfile
import unittest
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
