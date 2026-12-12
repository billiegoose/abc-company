import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import nix_execution as nx
import storage_policy as sp

DRV = '/nix/store/' + 'a'*32 + '-test.drv'
OUT = '/nix/store/' + 'b'*32 + '-test'
DEP = '/nix/store/' + 'c'*32 + '-dependency'
GB = 10**9


class NixExecutionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve()
        self.workspace = self.home/'worktree'
        self.workspace.mkdir()
        self.mock('storage_reclaim.worktrees', return_value=[self.workspace])
        self.config = self.home/'machine.json'
        self.config.touch()
        self.backing = self.home/'machine.raw'
        self.backing.touch()
        with self.backing.open('wb') as stream:
            stream.truncate(2*GB)
        self.free = 40*GB
        self.allocation = 3*GB
        self.mock('storage_policy.Path.home', return_value=self.home)
        self.mock('nix_execution.podman_storage', return_value=(self.config, self.backing))
        self.mock('nix_execution.allocated', side_effect=lambda path: self.allocation)
        self.mock('nix_execution.shutil.disk_usage', side_effect=lambda path: SimpleNamespace(free=self.free))
        self.mock('nix_execution.snapshot_free', return_value=True)
        self.quota = self.mock('nix_execution.require_guest_quota', return_value={'project': 42, 'used_bytes': GB, 'hard_bytes': 2*GB, 'used_inodes': 10, 'hard_inodes': 100})
        self.owner = sp.capacity_lease_path()/'owner.txt'
        self.owner.parent.mkdir(parents=True)
        self.record = dict(decision='admitted', workspace=str(self.workspace),
                           host_available_bytes=self.free, peak_bytes=10*GB,
                           additional_retained_bytes=10*GB, protected_bytes=2*GB,
                           retained_and_cache_bytes=70*GB, accounting_complete=True,
                           podman_backing_bytes=self.allocation,
                           podman_backing_path=str(self.backing), podman_includes_guest_nix=True)
        self.lease = self.write_owner()

    def mock(self, name, **kwargs):
        p = patch(name, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def write_owner(self, **changes):
        self.record.update(changes)
        data = json.dumps(self.record).encode()
        self.owner.write_bytes(data)
        return hashlib.sha256(data).hexdigest()

    def admit(self, peak=GB, owner=None):
        result = nx.Admission(self.workspace, self.lease if owner is None else owner, peak)
        result.begin()
        return result

    def test_container_has_explicit_bounded_writable_shared_memory(self):
        for readonly in (True, False):
            argv = nx.container_command('test', 'image', 30, 'true', readonly=readonly)
            self.assertIn('--read-only', argv)
            self.assertIn('--read-only-tmpfs=false', argv)
            self.assertIn('/dev/shm:rw,size=64m,mode=1777,nosuid,nodev,noexec', argv)
            self.assertNotIn('--shm-size=64m', argv)
            self.assertIn('fpgatool-nix:/nix:' + ('ro' if readonly else 'rw') + ',nocopy', argv)

    def test_raster_profile_preserves_container_boundary(self):
        args = nx.container_command('test', 'image', 30, 'true', profile='raster')
        self.assertIn('--memory=7g', args)
        self.assertIn('--memory-swap=7g', args)
        self.assertIn('--network=none', args)
        self.assertIn('--read-only', args)
        self.assertIn('fpgatool-nix:/nix:rw,nocopy', args)
        self.assertIn('--memory=4g', nx.container_command('test', 'image', 30, 'true', profile='raster', readonly=True))
        with self.assertRaisesRegex(ValueError, 'unknown Nix execution profile'):
            nx.container_command('test', 'image', 30, 'true', profile='arbitrary')

    def test_raster_profile_denies_insufficient_quota_before_writer(self):
        phases = self.fake_phases('cold')
        with self.assertRaisesRegex(ValueError, '8 GiB remaining'):
            nx.run_build(self.workspace, self.lease, DRV, 5*GB, profile='raster')
        self.assertEqual([p[0] for p in phases], ['outputs', 'cache'])

    def test_simulation_profile_preserves_limits_and_denies_small_store(self):
        argv = nx.container_command('test','image',30,'true',profile='simulation')
        self.assertIn('--memory=7g',argv)
        self.assertIn('--memory-swap=7g',argv)
        self.assertIn('--network=none',argv)
        self.assertIn('/tmp:rw,size=768m,nosuid,nodev',argv)
        phases = self.fake_phases('cold')
        with self.assertRaisesRegex(ValueError,'2 GiB remaining'):
            nx.run_build(self.workspace,self.lease,DRV,5*GB,profile='simulation')
        self.assertEqual([p[0] for p in phases],['outputs','cache'])

    def test_simulation_profile_requires_available_memory_before_writer(self):
        phases = self.fake_phases('cold')
        self.quota.return_value['hard_bytes'] = GB + 2*1024**3
        with patch.object(nx,'machine',return_value=SimpleNamespace(stdout='MemAvailable: 7340031 kB')):
            with self.assertRaisesRegex(ValueError,'7 GiB available'):
                nx.run_build(self.workspace,self.lease,DRV,5*GB,profile='simulation')
        self.assertEqual([p[0] for p in phases],['outputs','cache'])
        with patch.object(nx,'machine',return_value=SimpleNamespace(stdout='MemAvailable: 7340032 kB')):
            nx.run_build(self.workspace,self.lease,DRV,5*GB,profile='simulation')
        self.assertIn('build',[p[0] for p in phases])

    def test_missing_wrong_and_changed_lease(self):
        with self.assertRaisesRegex(ValueError, 'missing or changed'):
            self.admit(owner='f'*64)
        self.lease = self.write_owner(workspace=str(self.home))
        with self.assertRaisesRegex(ValueError, 'this worktree'):
            self.admit()
        self.lease = self.write_owner(workspace=str(self.workspace))
        admission = self.admit()
        self.write_owner(peak_bytes=9*GB)
        with self.assertRaisesRegex(ValueError, 'missing or changed'):
            admission.check()
        self.owner.unlink()
        with self.assertRaisesRegex(ValueError, 'missing or changed'):
            self.admit()

    def test_reservation_and_free_reserve_boundaries(self):
        self.lease = self.write_owner(retained_and_cache_bytes=200*GB,
                                      peak_bytes=GB, additional_retained_bytes=GB)
        self.admit()
        with self.assertRaisesRegex(ValueError, 'admitted'):
            self.admit(GB+1)
        self.free = 21*GB-1
        with self.assertRaisesRegex(ValueError, 'reserve|admitted'):
            self.admit()
        self.lease = self.write_owner(host_available_bytes=21*GB)
        self.free = 21*GB
        self.admit()
        self.free -= 1
        with self.assertRaisesRegex(ValueError, 'admitted|reserve'):
            self.admit()

    def test_external_backing_independent_reserve_and_growth(self):
        import os
        original_stat = Path.stat
        external_free = [40*GB]
        def stat(path, *args, **kwargs):
            value = original_stat(path, *args, **kwargs)
            if path == self.backing:
                fields = list(value)
                fields[2] += 1
                return os.stat_result(fields)
            return value
        with patch.object(Path, 'stat', autospec=True, side_effect=stat), patch.object(
                nx.shutil, 'disk_usage', side_effect=lambda path: SimpleNamespace(
                    free=external_free[0] if path == self.backing else self.free)):
            admission = self.admit(5*GB)
            self.assertTrue(admission.external_backing)
            self.free -= GB
            self.allocation += GB
            external_free[0] -= GB
            sample = admission.check()
            self.assertEqual(sample['operation_growth_bytes'], 2*GB)
            self.assertEqual(sample['external_available_bytes'], 39*GB)
            external_free[0] = 20*GB
            with self.assertRaisesRegex(ValueError, 'external backing free-space reserve'):
                admission.check()

    def test_whole_lease_must_be_admissible(self):
        self.lease = self.write_owner(retained_and_cache_bytes=200*GB,
                                      additional_retained_bytes=11*GB)
        with self.assertRaisesRegex(ValueError, 'incomplete|inconsistent'):
            self.admit(GB)
        self.lease = self.write_owner(additional_retained_bytes=10*GB,
                                      host_available_bytes=30*GB-1)
        with self.assertRaisesRegex(ValueError, 'invalid peak budget|reserve'):
            self.admit(GB)

    def test_backing_replacement_is_not_same_store_boundary(self):
        admission = self.admit()
        old = self.backing.with_suffix('.previous')
        self.backing.rename(old)
        with self.backing.open('wb') as stream:
            stream.truncate(2*GB)
        with self.assertRaisesRegex(ValueError, 'backing identity changed'):
            admission.check()

    def test_operation_high_water_independent_of_lease_high_water(self):
        admission = nx.Admission(self.workspace, self.lease, 2*GB)
        self.allocation += 3*GB
        admission.check()
        self.allocation -= 3*GB
        admission.begin()
        self.allocation += 2*GB
        with self.assertRaisesRegex(ValueError, 'own peak'):
            admission.check()

    def test_named_export_retains_realization_high_water(self):
        from nix_targets import retained_check, allocation_bound
        self.lease = self.write_owner(peak_bytes=4*GB, additional_retained_bytes=800_000_000)
        admission = self.admit(700_000_000)
        self.fake_phases()
        nx.run_build(self.workspace, self.lease, DRV, admission.peak, admission=admission)
        self.assertIsNotNone(admission.initial)
        self.free -= 400_000_000
        admission.check()
        self.free += 400_000_000
        with self.assertRaisesRegex(ValueError, 'own peak'):
            retained_check(admission, self.workspace, allocation_bound(64*1024**2))
        self.assertEqual(admission.operation_growth, 400_000_000)

    def test_named_export_retained_limit_distinct_from_peak(self):
        from nix_targets import retained_check, allocation_bound
        self.lease = self.write_owner(peak_bytes=4*GB, additional_retained_bytes=600_000_000)
        admission = self.admit(500_000_000)
        self.free -= 300_000_000
        # The old scratch-only boundary would admit this export.
        admission.reservation.check_scratch(self.workspace, 64*1024**2)
        with self.assertRaisesRegex(ValueError, 'own peak|retained growth'):
            retained_check(admission, self.workspace, allocation_bound(64*1024**2))
        # Before begin, lease-wide retained growth is independently enforced.
        # Once begin reserves the full operation peak, the operation bound can
        # be tighter than retained growth; both checks must remain in force.
        self.free += 300_000_000
        admission = nx.Admission(self.workspace, self.lease, 500_000_000)
        self.free -= 250_000_000
        admission.reservation.check_scratch(self.workspace, 64*1024**2)
        with self.assertRaisesRegex(ValueError, 'retained growth'):
            retained_check(admission, self.workspace, allocation_bound(64*1024**2, 80))

    def test_shared_backing_is_counted_once_and_inventory_required(self):
        admission = self.admit(2*GB)
        self.allocation += GB
        self.free -= GB
        result = admission.check()
        self.assertEqual(result['observed_growth_bytes'], GB)
        self.lease = self.write_owner(podman_includes_guest_nix=False)
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            self.admit()

    def test_operation_bound_and_no_reclamation_credit(self):
        admission = self.admit()
        self.allocation += GB-nx.MARGIN
        self.free -= GB-nx.MARGIN
        admission.check()
        self.allocation -= GB-nx.MARGIN
        self.free += GB-nx.MARGIN
        self.assertEqual(admission.check()['observed_growth_bytes'], GB-nx.MARGIN)
        with self.assertRaisesRegex(ValueError, 'own peak'):
            admission.check(nx.MARGIN+1)
        self.allocation += GB
        with self.assertRaisesRegex(ValueError, 'own peak'):
            admission.check()

    def test_cold_bound_uses_quota_headroom_not_logical_disk_size(self):
        self.mock('nix_execution.guest_available', return_value=50*GB)
        admission = self.admit()
        with self.assertRaisesRegex(ValueError, 'own peak'):
            admission.cold_bound('/guest/nix')
        admission = self.admit(5*GB)
        self.mock('nix_execution.guest_available', return_value=50*GB)
        bound, quota = admission.cold_bound('/guest/nix')
        self.assertEqual(bound, GB+nx.WRITE_MARGIN)
        self.assertEqual(admission.write_margin, nx.WRITE_MARGIN)
        self.assertEqual(quota['project'], 42)

    def test_cold_writer_stops_before_budget_and_reserve(self):
        self.mock('nix_execution.guest_available', return_value=50*GB)
        admission = self.admit(5*GB)
        admission.cold_bound('/guest/nix')
        self.allocation += 5*GB-nx.WRITE_MARGIN+1
        with self.assertRaisesRegex(ValueError, 'own peak'):
            admission.check()

    def test_large_logical_disk_small_quota_admitted(self):
        with self.backing.open('wb') as stream:
            stream.truncate(100*1024**3)
        self.mock('nix_execution.guest_available', return_value=50*GB)
        admission = self.admit(5*GB)
        bound, _ = admission.cold_bound('/guest/nix')
        self.assertLess(bound, 5*GB)
        admission.finish_writer()
        self.assertEqual(admission.write_margin, nx.MARGIN)

    def test_exhausted_inode_quota_denies_writer(self):
        self.quota.return_value['used_inodes'] = self.quota.return_value['hard_inodes']
        self.mock('nix_execution.guest_available', return_value=50*GB)
        with self.assertRaisesRegex(ValueError, 'quota exhausted'):
            self.admit(5*GB).cold_bound('/guest/nix')

    def fake_phases(self, cache='warm', fail=None):
        self.mock('nix_execution.provisioned_store', return_value=('pinned-image', '/guest/nix'))
        self.mock('nix_execution.guest_available', return_value=50*GB)
        self.mock('nix_execution.machine', return_value=Mock())
        phases = []
        def execute(name, image, attempt, phase, check, seconds, *args, readonly=False, after_remove=None, profile="default"):
            check()
            phases.append((phase, readonly, args))
            text = {'outputs': OUT+'\n', 'cache': cache+'\n',
                    'closure': json.dumps({DRV: {'references': [DEP], 'narHash': 'sha256-drv', 'narSize': 40},
                                           OUT: {'references': [DEP], 'narHash': 'sha256-test', 'narSize': 100},
                                           DEP: {'references': [], 'narHash': 'sha256-dep', 'narSize': 50}})}.get(phase, '')
            (attempt/(phase+'.log')).write_text(text)
            if after_remove is not None:
                after_remove()
            if phase == fail:
                raise KeyboardInterrupt('test interruption')
        self.mock('nix_execution.execute_container', side_effect=execute)
        return phases

    def test_missing_hard_quota_denies_cold_writer(self):
        phases = self.fake_phases('cold')
        self.quota.side_effect = ValueError('shared Nix store has no dedicated project quota')
        with self.assertRaisesRegex(ValueError, 'no dedicated project quota'):
            nx.run_build(self.workspace, self.lease, DRV, 5*GB)
        self.assertEqual([p[0] for p in phases], ['outputs', 'cache'])

    def test_quota_parser_rejects_missing_unlimited_and_overrun(self):
        self.assertEqual(nx.quota_row('#42 10 0 20 00 [------]', 42), (10, 20))
        for report in ('#0 10 0 0', '#42 10 0 0', '#42 21 0 20', '#42 10 0 20\n#42 10 0 20'):
            with self.assertRaises(ValueError):
                nx.quota_row(report, 42)

    def test_warm_cache_no_realization(self):
        phases = self.fake_phases()
        attempt = nx.run_build(self.workspace, self.lease, DRV, GB)
        self.assertEqual([p[0] for p in phases], ['outputs', 'cache', 'closure'])
        self.assertTrue(all(p[1] for p in phases))
        record = json.loads((attempt/'attempt.json').read_text())
        self.assertEqual((record['status'], record['cache']), ('passed', 'warm'))

    def test_cold_denied_before_writer_with_diagnostic(self):
        phases = self.fake_phases('cold')
        with self.assertRaisesRegex(ValueError, 'own peak'):
            nx.run_build(self.workspace, self.lease, DRV, GB)
        self.assertEqual([p[0] for p in phases], ['outputs', 'cache'])
        attempt, = self.workspace.glob('tools/fpgatool/build/nix-attempts/*')
        record = json.loads((attempt/'attempt.json').read_text())
        self.assertEqual((record['status'], record['cache']), ('failed', 'cold'))
        self.assertIn('own peak', record['error'])

    def test_cold_build_and_protected_evidence(self):
        phases = self.fake_phases('cold')
        attempt = nx.run_build(self.workspace, self.lease, DRV, 5*GB, protect=True)
        self.assertEqual([p[0] for p in phases], ['outputs','cache','build','closure','protect','verify-roots'])
        self.assertFalse(phases[2][1])
        self.assertIn(DRV+'^*', phases[2][2])
        record = json.loads((attempt/'attempt.json').read_text())
        self.assertEqual(record['root_paths'], [DRV, OUT])
        self.assertIn(DRV, phases[4][2])
        self.assertIn(OUT, phases[4][2])
        registry = sp.load_policy()['protected_registry']['shared_evidence']['protected_roots']
        self.assertTrue(any(attempt.is_relative_to(self.home/'.local/share/abc-company/fpga'/root) for root in registry))

    def test_protected_closure_excluded_even_if_reported_gc_dead(self):
        self.fake_phases()
        attempt = nx.run_build(self.workspace, self.lease, DRV, 5*GB, protect=True)
        unused = '/nix/store/' + 'd'*32 + '-unused'
        paths = [DRV, OUT, DEP, unused]
        self.assertEqual(nx.ordinary_store_candidates(paths, paths), [unused])
        self.assertEqual(nx.ordinary_store_candidates(paths, []), [])
        (attempt/'closure.log').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'ordinary eviction denied'):
            nx.ordinary_store_candidates(paths, paths)

    def test_wrong_podman_connection_refused(self):
        info = {'State': 'running', 'Rootful': False, 'Name': 'local',
                'SSHConfig': {'RemoteUsername': 'core', 'Port': 1234}}
        connection = {'Default': True, 'IsMachine': True, 'Name': 'local',
                      'URI': 'ssh://core@127.0.0.1:1234/run/user/501/podman/podman.sock'}
        with patch.dict('os.environ', {}, clear=True):
            with patch.object(nx, 'podman_json', side_effect=[info, [connection]]):
                nx.verify_machine_connection()
            with patch.object(nx, 'podman_json', side_effect=[info, [dict(connection, Name='remote')]]):
                with self.assertRaisesRegex(ValueError, 'rootless local machine'):
                    nx.verify_machine_connection()
        with patch.dict('os.environ', {'CONTAINER_HOST': 'ssh://elsewhere'}):
            with self.assertRaisesRegex(ValueError, 'override'):
                nx.verify_machine_connection()

    def test_partial_protection_and_interruption_keep_evidence(self):
        self.fake_phases(fail='protect')
        with self.assertRaises(KeyboardInterrupt):
            nx.run_build(self.workspace, self.lease, DRV, 5*GB, protect=True)
        attempt, = self.home.glob('.local/share/abc-company/fpga/evidence/nix/*')
        record = json.loads((attempt/'attempt.json').read_text())
        self.assertEqual(record['status'], 'interrupted')
        self.assertEqual(record['retention'], 'protected')
        self.assertEqual(record['root_paths'], [DRV, OUT])
        self.assertTrue((attempt/'closure.log').is_file())
        with self.assertRaisesRegex(ValueError, 'ordinary eviction denied'):
            nx.ordinary_store_candidates([OUT], [OUT])

    def test_unverified_writeback_keeps_marker(self):
        self.mock('nix_execution.subprocess.run', return_value=Mock(returncode=0))
        self.mock('nix_execution.monitor_bounded_command', return_value=Mock())
        self.mock('nix_execution.remove_container', return_value=None)
        self.mock('nix_execution.verify_absent', return_value=None)
        def flush():
            self.assertTrue(sp.nix_execution_marker().exists())
            raise ValueError('sync failed')
        with self.assertRaisesRegex(ValueError, 'sync failed'):
            nx.execute_container('test-container', 'image', self.home, 'test', lambda: None,
                                 1, 'nix', after_remove=flush)
        self.assertTrue(sp.nix_execution_marker().exists())

    def test_final_accounting_can_consume_stop_margin(self):
        self.mock('nix_execution.guest_available', return_value=50*GB)
        admission = self.admit(5*GB)
        admission.cold_bound('/guest/nix')
        self.allocation += 4*GB
        with self.assertRaisesRegex(ValueError, 'own peak'):
            admission.check()
        admission.finish_writer()
        self.assertEqual(admission.write_margin, nx.MARGIN)
        self.assertEqual(admission.operation_growth, 4*GB)

    def test_failed_removal_blocks_all_reservations(self):
        self.mock('nix_execution.subprocess.run', return_value=Mock(returncode=0))
        self.mock('nix_execution.monitor_bounded_command', side_effect=KeyboardInterrupt())
        self.mock('nix_execution.remove_container', side_effect=ValueError('cleanup failed'))
        with self.assertRaisesRegex(ValueError, 'cleanup failed'):
            nx.execute_container('test-container', 'image', self.home, 'test', lambda: None, 1, 'nix')
        self.assertTrue(sp.nix_execution_marker().is_file())
        with self.assertRaisesRegex(ValueError, 'unresolved Nix'):
            sp.build_reservation(self.workspace, self.lease)

    def test_ambiguous_create_retains_marker_even_after_absence(self):
        self.mock('nix_execution.subprocess.run', side_effect=KeyboardInterrupt())
        self.mock('nix_execution.remove_container', return_value=None)
        self.mock('nix_execution.verify_absent', return_value=None)
        with self.assertRaises(KeyboardInterrupt):
            nx.execute_container('test-container', 'image', self.home, 'test', lambda: None, 1, 'nix')
        self.assertTrue(sp.nix_execution_marker().is_file())

    def test_execution_interrupt_removes_and_verifies_container(self):
        self.mock('nix_execution.subprocess.run', return_value=Mock(returncode=0))
        self.mock('nix_execution.monitor_bounded_command', side_effect=KeyboardInterrupt())
        remove = self.mock('nix_execution.remove_container', return_value=None)
        absent = self.mock('nix_execution.verify_absent', return_value=None)
        with self.assertRaises(KeyboardInterrupt):
            nx.execute_container('test-container', 'image', self.home, 'test', lambda: None, 1, 'nix')
        remove.assert_called_once_with('test-container')
        absent.assert_called_once_with('test-container')
        self.assertFalse(sp.nix_execution_marker().exists())


if __name__ == '__main__':
    unittest.main()
