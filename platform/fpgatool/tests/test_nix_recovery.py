"""Ordinary admission recovers only proven terminated Nix container attempts."""
import fcntl
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import build_guard as bg
import nix_execution as nx
import nix_recovery as recovery
import storage_policy as sp


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.workspace = self.home/'worktree'
        self.workspace.mkdir()
        self.lease = self.home/'capacity.lock'
        self.marker = self.lease.with_suffix('.nix-active.json')
        self.attempt = self.workspace/'platform/fpgatool/build/nix-attempts'/('a'*32)
        self.attempt.mkdir(parents=True)
        self.manifest = self.attempt/'attempt.json'
        self.name = 'abc-nix-'+self.attempt.name+'-build'
        self.cid = 'b'*64
        self.identity = {'name': 'vm', 'created': '2026-12-01', 'backing': '/disk', 'device': 1, 'inode': 2, 'size': 3}
        self.image = 'pinned-image'
        self.mount = '/guest/nix'
        self.free = 40*10**9
        self.present = True
        self.active = []
        self.removals = []
        self.record = dict(schema=1, retention='ordinary', attempt_id=self.attempt.name,
                           container_prefix='abc-nix-'+self.attempt.name, workspace=str(self.workspace),
                           peak_bytes=None, protected_root=None, lease_sha256='c'*64, volume=nx.VOLUME,
                           image=self.image, guest_mount=self.mount, status='running', phase='build')
        self.manifest.write_text(json.dumps(self.record))
        self.data = dict(container=self.name, attempt=str(self.attempt), phase='build')
        self.write_marker()
        self.container = {'Id': self.cid, 'Name': self.name, 'ImageName': self.image,
                          'RestartCount': 0, 'HostConfig': {'RestartPolicy': {'Name': 'no'}, 'AutoRemove': False,
                          'NetworkMode': 'none', 'ReadonlyRootfs': True},
                          'State': {'Status': 'exited', 'Pid': 0, 'Running': False, 'Paused': False,
                                    'Restarting': False, 'Dead': False, 'StartedAt': '2026-12-12T12:00:00Z',
                                    'FinishedAt': '2026-12-12T12:01:00Z'},
                          'Mounts': [{'Type': 'volume', 'Name': nx.VOLUME, 'Destination': '/nix', 'Source': self.mount}]}
        self.mock(bg, 'capacity_lease_path', return_value=self.lease)
        self.mock(sp, 'capacity_lease_path', return_value=self.lease)
        self.mock(bg.shutil, 'disk_usage', side_effect=lambda p: SimpleNamespace(free=self.free))
        self.mock(nx, 'podman_storage', return_value=(self.home, self.home))
        self.mock(recovery, 'machine_identity', return_value=self.identity)
        self.mock(nx, 'provisioned_store', return_value=(self.image, self.mount))
        self.sync = self.mock(nx, 'machine')
        self.mock(nx, 'podman_json', side_effect=self.podman_json)
        self.mock(recovery.subprocess, 'check_output', return_value=b'worktree '+str(self.workspace).encode()+b'\0')
        self.run = self.mock(recovery.subprocess, 'run', side_effect=self.command)

    def mock(self, obj, key, **kwargs):
        p = patch.object(obj, key, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def write_marker(self, **changes):
        self.data.update(changes)
        self.marker.write_text(json.dumps(self.data))

    def podman_json(self, *args):
        if args == ('ps', '--format', 'json'):
            return self.active
        self.assertEqual(args, ('container', 'inspect', self.name))
        self.assertTrue(self.present)
        return [self.container]

    def command(self, argv, **kwargs):
        if argv[:3] == ['podman', 'container', 'exists']:
            self.assertIn(argv[3], (self.name, self.cid))
            return SimpleNamespace(returncode=0 if self.present else 1)
        self.assertEqual(argv, ['podman', 'rm', self.cid])
        self.assertTrue(self.present)
        self.removals.append(argv)
        self.present = False
        return SimpleNamespace(returncode=0)

    def recover(self):
        with bg.build_guard(self.workspace) as guard:
            self.assertIs(bg.current_guard(), guard)
            self.assertFalse(self.marker.exists())
            with guard.lock_scratch():
                pass

    def denied(self, reason):
        original = self.marker.read_bytes()
        with self.assertRaisesRegex(ValueError, reason):
            self.recover()
        self.assertEqual(self.marker.read_bytes(), original)
        self.assertEqual(self.removals, [])

    def test_legacy_stopped_container_recovered(self):
        self.recover()
        self.assertEqual(len(self.removals), 1)
        record = json.loads(self.manifest.read_text())
        self.assertEqual((record['status'], record['cleanup']), ('interrupted', 'verified-absent'))
        self.assertEqual(record['interruption_recovery']['container_id'], self.cid)
        self.assertEqual(record['retention'], 'ordinary')
        self.recover()
        self.assertEqual(len(self.removals), 1)

    def test_pre_migration_worktree_recovery(self):
        legacy = self.workspace/'tools/fpgatool/build/nix-attempts'/self.attempt.name
        legacy.parent.mkdir(parents=True)
        self.attempt.rename(legacy)
        self.attempt = legacy
        self.manifest = legacy/'attempt.json'
        self.write_marker(attempt=str(legacy))
        self.recover()
        self.assertEqual(json.loads(self.manifest.read_text())['cleanup'], 'verified-absent')

    def test_absent_without_create_acknowledgement_remains_ambiguous(self):
        self.present = False
        self.denied('remote creation/termination is ambiguous')
        self.write_marker(machine=self.identity, container_id=None)
        self.denied('remote creation/termination is ambiguous')

    def test_absent_with_acknowledgement_recovers(self):
        self.present = False
        self.write_marker(machine=self.identity, container_id=self.cid)
        self.recover()
        self.assertEqual(self.removals, [])

    def test_live_and_uncertain_states_fail_closed(self):
        for state in ('running', 'restarting', 'paused', 'created', 'unknown', 'stopping'):
            with self.subTest(state=state):
                self.container['State']['Status'] = state
                self.denied('not definitively terminated')
        self.container['State']['Status'] = 'exited'
        self.container['State']['Restarting'] = True
        self.denied('not definitively terminated')

    def test_other_active_writer_prevents_recovery(self):
        self.active = [{'Id': 'other'}]
        self.denied('another active Podman container')

    def test_explicit_lease_prevents_recovery(self):
        self.lease.mkdir()
        self.denied('maintenance lease')
        self.run.assert_not_called()

    def test_contention_prevents_even_inspection(self):
        with self.lease.with_suffix('.scratch.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.denied('another FPGA build')
        self.run.assert_not_called()

    def test_unavailable_podman_preserves_marker(self):
        self.run.side_effect = subprocess.TimeoutExpired('podman', 15)
        self.denied('unresolved Nix execution')
        self.run.side_effect = lambda *a, **k: SimpleNamespace(returncode=125)
        self.denied('cannot establish existence')

    def test_malformed_legacy_noncontainer_and_protected_markers(self):
        self.marker.write_text('{broken')
        self.denied('unresolved Nix execution')
        self.write_marker(phase='host-evaluation')
        self.denied('phase or name differs')
        self.write_marker(phase='build')
        self.record['retention'] = 'protected'
        self.manifest.write_text(json.dumps(self.record))
        self.denied('not an ordinary automatic-guard')

    def test_wrong_container_and_machine_identity(self):
        self.write_marker(machine=self.identity, container_id='d'*64)
        self.denied('container ID changed')
        self.write_marker(machine=dict(self.identity, inode=7), container_id=self.cid)
        self.denied('backing identity changed')

    def test_changed_marker_never_removed(self):
        original = self.marker.read_bytes()
        def inspect(*args):
            if args[:1] == ('container',):
                self.marker.write_bytes(original+b' ')
            return self.podman_json(*args)
        with patch.object(nx, 'podman_json', side_effect=inspect):
            with self.assertRaisesRegex(ValueError, 'record changed|unsafe recovery record'):
                self.recover()
        self.assertEqual(self.marker.read_bytes(), original+b' ')
        self.assertEqual(self.removals, [])

    def test_interruption_after_remove_is_recoverable(self):
        def interrupt(argv, **kwargs):
            result = self.command(argv, **kwargs)
            if argv[1] == 'rm':
                raise KeyboardInterrupt()
            return result
        original = self.marker.read_bytes()
        with patch.object(recovery.subprocess, 'run', side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.recover()
        self.assertFalse(self.present)
        self.assertEqual(self.marker.read_bytes(), original)
        record = json.loads(self.manifest.read_text())
        self.assertEqual(record['cleanup'], 'unresolved')
        self.recover()
        self.assertEqual(len(self.removals), 1)
        self.assertEqual(json.loads(self.manifest.read_text())['cleanup'], 'verified-absent')

    def test_interruption_before_remove_replays(self):
        def interrupt(argv, **kwargs):
            if argv[1] == 'rm':
                raise KeyboardInterrupt()
            return self.command(argv, **kwargs)
        with patch.object(recovery.subprocess, 'run', side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.recover()
        self.assertTrue(self.present)
        self.recover()
        self.assertEqual(len(self.removals), 1)

    def test_sync_failure_keeps_proof_and_allows_retry(self):
        self.sync.side_effect = subprocess.TimeoutExpired('sync', 30)
        with self.assertRaisesRegex(ValueError, 'unresolved Nix execution'):
            self.recover()
        self.assertFalse(self.present)
        self.assertTrue(self.marker.exists())
        self.sync.side_effect = None
        self.recover()
        self.assertEqual(len(self.removals), 1)

    def test_free_space_floor_still_applies(self):
        self.free = 20*10**9
        self.denied('disk space below')
        self.run.assert_not_called()
        self.free = 40*10**9
        self.recover()

    def test_ordinary_export_recovers_without_changing_passed_execution(self):
        directory = self.attempt.parent.parent/'nix-developer'/('e'*32)
        directory.mkdir(parents=True)
        self.record.update(status='passed', derivation='drv', outputs=['output'])
        self.manifest.write_text(json.dumps(self.record))
        original = self.manifest.read_bytes()
        dev = directory/'developer.json'
        dev.write_text(json.dumps(dict(status='running', qualification=False, derivation='drv', execution=str(self.attempt))))
        self.name = self.record['container_prefix']+'-export-0'
        self.container['Name'] = self.name
        self.write_marker(attempt=str(directory), container=self.name, phase='output-0')
        self.recover()
        self.assertEqual(self.manifest.read_bytes(), original)
        self.assertEqual(json.loads(dev.read_text())['status'], 'interrupted')

    def test_new_execution_acknowledges_exact_id_before_start(self):
        self.marker.unlink()
        with bg.build_guard(self.workspace) as guard:
            def create(argv, **kwargs):
                self.assertEqual(argv[:2], ['podman', 'create'])
                self.assertIsNone(json.loads(self.marker.read_text())['container_id'])
                self.assertEqual(kwargs['pass_fds'], (guard.lock.fileno(),))
                return SimpleNamespace(stdout=self.cid+'\n')
            def start(argv, log, check, **kwargs):
                self.assertEqual(argv[-1], self.cid)
                self.assertEqual(kwargs['pass_fds'], (guard.lock.fileno(),))
                self.assertEqual(json.loads(self.marker.read_text())['container_id'], self.cid)
                return Mock()
            with patch.object(nx.subprocess, 'run', side_effect=create), patch.object(nx, 'monitor_bounded_command', side_effect=start), patch.object(nx, 'remove_container') as remove, patch.object(nx, 'verify_absent') as absent:
                nx.execute_container(self.name, self.image, self.attempt, 'build', guard.check, 30, 'true')
            remove.assert_called_once_with(self.cid)
            self.assertEqual([c.args[0] for c in absent.call_args_list], [self.name, self.cid])
            self.assertFalse(self.marker.exists())

    def test_new_lost_create_response_does_not_remove_or_clear(self):
        self.marker.unlink()
        with bg.build_guard(self.workspace) as guard:
            with patch.object(nx.subprocess, 'run', side_effect=subprocess.TimeoutExpired('podman create', 30)), patch.object(nx, 'remove_container') as remove, patch.object(nx, 'monitor_bounded_command') as start:
                with self.assertRaises(subprocess.TimeoutExpired):
                    nx.execute_container(self.name, self.image, self.attempt, 'build', guard.check, 30, 'true')
            remove.assert_not_called()
            start.assert_not_called()
            self.assertIsNone(json.loads(self.marker.read_text())['container_id'])
        self.present = False
        self.denied('remote creation/termination is ambiguous')

    def test_removal_failure_does_not_clear_marker(self):
        original = self.marker.read_bytes()
        def fail(argv, **kwargs):
            if argv[1] == 'rm':
                raise subprocess.CalledProcessError(1, argv)
            return self.command(argv, **kwargs)
        with patch.object(recovery.subprocess, 'run', side_effect=fail):
            with self.assertRaisesRegex(ValueError, 'unresolved Nix execution'):
                self.recover()
        self.assertEqual(self.marker.read_bytes(), original)
        self.assertTrue(self.present)
        self.recover()

    def test_changed_attempt_record_denies_recovery(self):
        original = self.manifest.read_bytes()
        def inspect(*args):
            if args[:1] == ('container',):
                self.manifest.write_bytes(original+b' ')
            return self.podman_json(*args)
        with patch.object(nx, 'podman_json', side_effect=inspect):
            self.denied('record changed|unsafe recovery record')
        self.assertEqual(self.manifest.read_bytes(), original+b' ')
