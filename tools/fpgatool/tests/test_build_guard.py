import fcntl
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import build_guard as bg
import nix_execution as nx


class BuildGuardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.workspace = Path(temp.name).resolve()
        self.lease = self.workspace/'capacity.lock'
        self.free = 40 * 10**9
        for patcher in (patch.object(bg, 'capacity_lease_path', return_value=self.lease),
                        patch.object(bg, 'require_no_unresolved_nix'),
                        patch.object(bg.shutil, 'disk_usage', side_effect=lambda path: SimpleNamespace(free=self.free))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_no_operator_lease_and_nested_build(self):
        with bg.build_guard(self.workspace) as guard:
            self.assertFalse(self.lease.exists())
            with bg.build_guard(self.workspace) as inner:
                self.assertIs(guard, inner)
            with guard.lock_scratch() as fd:
                self.assertGreaterEqual(fd, 0)
            self.assertIs(bg.current_guard(), guard)
        self.assertIsNone(bg.current_guard())

    def test_cross_process_guard_inherits_exclusive_descriptor(self):
        import json, os, subprocess, sys
        script = """
import sys
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import build_guard as bg
workspace = Path(sys.argv[1])
with patch.object(bg, 'capacity_lease_path', return_value=workspace/'capacity.lock'), patch.object(bg, 'require_no_unresolved_nix'), patch.object(bg.shutil, 'disk_usage', return_value=SimpleNamespace(free=40*10**9)):
    with bg.build_guard(workspace) as guard:
        assert guard.owner_sha256 == sys.argv[2]
        with guard.lock_scratch():
            guard.check()
"""
        with bg.build_guard(self.workspace) as guard:
            fd = guard.lock.fileno()
            env = dict(os.environ, PYTHONPATH=str(Path(bg.__file__).parent))
            env[bg.INHERITED_GUARD] = json.dumps(dict(fd=fd, workspace=str(self.workspace), owner=guard.owner_sha256, explicit=None))
            argv = [sys.executable, '-c', script, str(self.workspace), guard.owner_sha256]
            subprocess.run(argv, env=env, pass_fds=(fd,), check=True, timeout=20)
            with self.lease.with_suffix('.scratch.lock').open('a') as contender:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(contender, fcntl.LOCK_EX | fcntl.LOCK_NB)
            forged = dict(env)
            forged[bg.INHERITED_GUARD] = json.dumps(dict(fd=fd, workspace=str(self.workspace/'other'), owner=guard.owner_sha256, explicit=None))
            self.assertNotEqual(subprocess.run(argv, env=forged, pass_fds=(fd,), capture_output=True, timeout=20).returncode, 0)

    def test_contention(self):
        with self.lease.with_suffix('.scratch.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(ValueError, 'another FPGA build'):
                with bg.build_guard(self.workspace):
                    self.fail('contending build was admitted')

    def test_existing_maintenance_lease_untouched(self):
        self.lease.mkdir()
        owner = self.lease/'owner.txt'
        owner.write_text('existing owner')
        with self.assertRaisesRegex(ValueError, 'maintenance lease'):
            with bg.build_guard(self.workspace):
                self.fail('admitted while maintenance active')
        self.assertEqual(owner.read_text(), 'existing owner')

    def test_preflight_and_runtime_floor(self):
        self.free = 20 * 10**9
        with self.assertRaisesRegex(ValueError, 'disk space below'):
            with bg.build_guard(self.workspace):
                self.fail('low-space build was admitted')
        self.free = 40 * 10**9
        with bg.build_guard(self.workspace) as guard:
            self.free = 20 * 10**9 + bg.STOP_MARGIN - 1
            with self.assertRaisesRegex(ValueError, 'disk space below'):
                guard.check()
        self.free = 40 * 10**9
        with bg.build_guard(self.workspace):
            pass

    def test_pressure_reclamation_precedes_writer_and_remeasures(self):
        self.free = 21 * 10**9
        def reclaim(workspace, owner, *, pressure):
            self.assertIsNotNone(bg.current_guard())
            self.assertEqual(owner, bg.current_guard().owner_sha256)
            self.assertTrue(pressure)
            self.free = 40 * 10**9
        with patch('storage_reclaim.reclaim_attempts', side_effect=reclaim) as reclaim_cache, patch('storage_reclaim.native_store_reclaim') as store:
            with bg.build_guard(self.workspace) as guard:
                self.assertEqual(guard.check()['minimum_available_bytes'], self.free)
                self.free = 21 * 10**9
                with self.assertRaisesRegex(ValueError, 'disk space below'):
                    guard.check()
            reclaim_cache.assert_called_once()
            store.assert_not_called()

    def test_actual_write_bound_and_external_backing(self):
        backing = self.workspace/'guest.raw'
        backing.touch()
        with bg.build_guard(self.workspace) as guard:
            with self.assertRaisesRegex(ValueError, 'disk space below'):
                guard.check(21 * 10**9)
            with patch.object(nx, 'podman_storage', return_value=(backing, backing)):
                admission = nx.MonitoredAdmission(self.workspace, guard)
                with patch.object(bg.shutil, 'disk_usage', side_effect=lambda p: SimpleNamespace(free=19*10**9 if p == backing else 40*10**9)):
                    with self.assertRaisesRegex(ValueError, 'disk space below'):
                        admission.check()

    def test_removed_scratch_is_monitored_on_original_volume(self):
        with bg.build_guard(self.workspace) as guard:
            scratch = self.workspace/'temporary'
            scratch.mkdir()
            guard.check_scratch(scratch, 0)
            scratch.rmdir()
            def measure(path):
                self.assertTrue(path.exists())
                return SimpleNamespace(free=self.free)
            with patch.object(bg.shutil, 'disk_usage', side_effect=measure):
                guard.check()
                self.free = 19*10**9
                with self.assertRaisesRegex(ValueError, 'disk space below'):
                    guard.check()

    def test_unresolved_writer_blocks_new_operation(self):
        with patch.object(bg, 'require_no_unresolved_nix', side_effect=ValueError('unresolved Nix execution')):
            with self.assertRaisesRegex(ValueError, 'unresolved'):
                with bg.build_guard(self.workspace):
                    self.fail('unresolved writer was ignored')

    def test_quota_required_without_full_quota_host_reservation(self):
        backing = self.workspace/'guest.raw'
        backing.touch()
        with bg.build_guard(self.workspace) as guard, patch.object(nx, 'podman_storage', return_value=(backing, backing)):
            admission = nx.MonitoredAdmission(self.workspace, guard)
            quota = {'hard_bytes': 100*10**9, 'used_bytes': 1, 'hard_inodes': 100, 'used_inodes': 1}
            with patch.object(nx, 'require_guest_quota', return_value=quota), patch.object(nx, 'guest_available', return_value=10*10**9):
                bound, actual = admission.cold_bound('/var/store')
                self.assertEqual(bound, nx.WRITE_MARGIN)
                self.assertEqual(actual, quota)
                quota['used_inodes'] = quota['hard_inodes']
                with self.assertRaisesRegex(ValueError, 'quota exhausted'):
                    admission.cold_bound('/var/store')
