from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from storage_policy import Capacity, admission_failure, build_reservation, load_policy


class StoragePolicyTests(unittest.TestCase):
    def setUp(self):
        self.capacity = Capacity(5_000_000_000, 109_366_486_528,
                                 23_000_000_000, 3_000_000_000,
                                 1_000_000_000, True, True)

    def test_decimal_reserve_and_exact_boundaries(self):
        policy = load_policy()
        self.assertIsNone(policy['retained_artifact_and_cache_budget_bytes'])
        self.assertFalse(policy['budget_basis']['aggregate_retention_cap_enabled'])
        self.assertEqual(policy['minimum_host_free_bytes'], 20_000_000_000)
        self.assertEqual(policy['max_concurrent_disk_intensive_operations'], 1)
        self.assertIsNone(admission_failure(self.capacity))

    def test_retained_growth_can_exceed_former_fixed_cap(self):
        self.assertIsNone(admission_failure(replace(
            self.capacity, additional_retained_bytes=1_000_000_001)))

    def test_peak_host_reserve_over_by_one_byte(self):
        self.assertIn('reserve', admission_failure(replace(
            self.capacity, peak_additional_bytes=3_000_000_001)))

    def test_large_existing_retention_is_not_a_separate_limit(self):
        self.assertIsNone(admission_failure(replace(
            self.capacity, retained_and_cache_bytes=200_000_000_000,
            additional_retained_bytes=0)))

    def test_protected_evidence_does_not_create_an_artificial_conflict(self):
        large = replace(self.capacity, protected_bytes=200_000_000_000,
                        retained_and_cache_bytes=200_000_000_000)
        self.assertIsNone(admission_failure(large))
        self.assertIn('reserve', admission_failure(replace(
            large, host_available_bytes=22_999_999_999)))

    def test_unknown_measurement_or_contention_denied(self):
        for field in ('accounting_complete', 'lease_owned'):
            with self.subTest(field=field):
                self.assertIsNotNone(admission_failure(replace(self.capacity, **{field: False})))
        self.assertIsNotNone(admission_failure(replace(
            self.capacity, other_disk_intensive_operation=True)))

    def test_negative_and_inconsistent_estimates_denied(self):
        self.assertIn('invalid', admission_failure(replace(self.capacity, peak_additional_bytes=-1)))
        self.assertIn('invalid', admission_failure(replace(self.capacity, host_available_bytes=True)))
        self.assertIn('inconsistent', admission_failure(replace(self.capacity, peak_additional_bytes=0)))
        self.assertIn('inconsistent', admission_failure(replace(self.capacity, protected_bytes=110_366_486_528)))

    def test_task2_reported_bounded_reservation(self):
        capacity = Capacity(5_000_000_000, 70_366_486_528,
                            62_273_171_456, 5_000_000_000,
                            1_000_000_000, True, True)
        self.assertIsNone(admission_failure(capacity))
        self.assertIn('reserve', admission_failure(replace(
            capacity, host_available_bytes=24_999_999_999)))

    def test_every_definitive_bitstream_has_protected_parent(self):
        registry = load_policy()['protected_registry']
        original_attempts = (
            'rounded_rdc2_staged_vbi_v1',
            'runtime_font_cold_seed1_1796071141',
            'runtime_font_hot_seed4_1796077707',
            'raster_engine_20261130_234213_8a5aff77',
        )
        for attempt in original_attempts:
            self.assertIn(
                f'tools/fpgatool/build/basys3/{attempt}/raster-rounded-1080p60-basys3.bit',
                registry['definitive_bitstreams'])
        for path, digest in registry['definitive_bitstreams'].items():
            self.assertIn(str(Path(path).parent), registry['protected_roots'])
            self.assertRegex(digest, r'^[a-f0-9]{64}$')

    def test_guarded_openxc7_evidence_is_protected(self):
        registry = load_policy()['protected_registry']['shared_evidence']
        manifest = Path(__file__).resolve().parents[1] / 'experiments/additive/sequential-evidence.json'
        evidence = json.loads(manifest.read_text())['openxc7']['guarded_continuation']
        roots = [Path(root) for root in registry['protected_roots']]

        def check(value):
            if isinstance(value, dict):
                if 'file' in value:
                    path = Path(value['file'])
                    self.assertTrue(any(path.is_relative_to(root) for root in roots), str(path))
                else:
                    for child in value.values():
                        check(child)
            elif isinstance(value, list):
                for child in value:
                    check(child)

        check(evidence)

    def test_reservation_checks_worktree_lease_identity_and_unspent_peak(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, 'home', return_value=Path(tmp)):
            root = Path(tmp).resolve()
            owner = root/'.yardmaster/resources/abc-company/build-capacity.lock/owner.txt'
            owner.parent.mkdir(parents=True)
            record = {'workspace': str(root), 'decision': 'admitted',
                      'host_available_bytes': 23_000_000_000, 'peak_bytes': 2_000_000_000}
            owner.write_text(json.dumps(record))
            with self.assertRaisesRegex(ValueError, 'this worktree'):
                build_reservation(root/'another')
            with self.assertRaisesRegex(ValueError, 'lease missing or changed'):
                build_reservation(root, 'a'*64)
            reservation = build_reservation(root)
            with patch('storage_policy.shutil.disk_usage', return_value=SimpleNamespace(free=22_000_000_000)):
                reservation.check_scratch(root, 1_000_000_000)
                with self.assertRaisesRegex(ValueError, 'reserved scratch'):
                    reservation.check_scratch(root, 1_000_000_001)
            owner.write_text(json.dumps(dict(record, peak_bytes=1_000_000_000)))
            with self.assertRaisesRegex(ValueError, 'lease missing or changed'):
                reservation.check_scratch(root, 1)

    def test_external_backing_requires_inventory_and_combined_unspent_peak(self):
        from storage_policy import BuildReservation
        home, backing = Mock(), Mock()
        home.stat.return_value.st_dev = 1
        backing.stat.return_value.st_dev = 2
        backing.__str__ = Mock(return_value='/external/podman.raw')
        record = dict(accounting_complete=True, podman_includes_guest_nix=True,
                      podman_backing_path=str(backing), external_available_bytes=24_000_000_000)
        reservation = BuildReservation('a'*64, 30_000_000_000, 4_000_000_000, 20_000_000_000)
        def usage(path):
            return SimpleNamespace(free=29_000_000_000 if path is home else 22_000_000_000)
        with (patch('storage_policy.Path.home', return_value=home),
              patch('storage_policy.shutil.disk_usage', side_effect=usage),
              patch('storage_policy.read_capacity_owner', side_effect=lambda _: (json.dumps(record), 'a'*64))):
            reservation.check_scratch(backing, 1_000_000_000)
            with self.assertRaisesRegex(ValueError, 'reserved scratch'):
                reservation.check_scratch(backing, 1_000_000_001)
            record['external_available_bytes'] = 22_000_000_000
            with self.assertRaisesRegex(ValueError, 'reserved scratch'):
                reservation.check_scratch(backing, 2_000_000_001)
            for key in tuple(record):
                value = record.pop(key)
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'build volume'):
                    reservation.check_scratch(backing, 1)
                record[key] = value

    def test_nested_owner_keeps_the_actual_exclusive_scratch_lock(self):
        import fcntl
        from storage_policy import capacity_lease_path
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, 'home', return_value=Path(tmp)):
            root = Path(tmp).resolve()
            owner = capacity_lease_path()/'owner.txt'
            owner.parent.mkdir(parents=True)
            owner.write_text(json.dumps(dict(workspace=str(root), decision='admitted',
                                            host_available_bytes=30_000_000_000, peak_bytes=5_000_000_000)))
            reservation = build_reservation(root)
            with reservation.lock_scratch() as outer:
                with build_reservation(root).lock_scratch() as nested:
                    self.assertEqual(outer, nested)
                with capacity_lease_path().with_suffix('.scratch.lock').open('a') as contender:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(contender, fcntl.LOCK_EX | fcntl.LOCK_NB)
                owner.write_text(owner.read_text()+'\n')
                with self.assertRaisesRegex(ValueError, 'lease missing or changed'):
                    with reservation.lock_scratch():
                        self.fail('changed owner borrowed the lock')
            with capacity_lease_path().with_suffix('.scratch.lock').open('a') as contender:
                fcntl.flock(contender, fcntl.LOCK_EX | fcntl.LOCK_NB)


if __name__ == '__main__':
    unittest.main()
