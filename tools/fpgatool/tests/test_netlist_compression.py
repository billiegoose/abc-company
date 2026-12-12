"""Exercise the host compression boundary without a build or board."""

from argparse import Namespace
import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fpgatool
import implementation
import netlist_compression as compression
import storage_policy
import targets


class NetlistCompressionTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.top = self.directory/'pipelinec/top'
        self.top.mkdir(parents=True)
        self.netlist = self.top/'top.json'
        self.contents = b'{"creator":"Yosys test","modules":{"top":{"data":"' + b'a' * 460000 + b'"}}}'
        self.netlist.write_bytes(self.contents)
        self.reservation = Mock(spec=storage_policy.BuildReservation)
        lock = self.enterContext(tempfile.TemporaryFile(dir=self.directory))
        self.reservation.lock_scratch.return_value = contextlib.nullcontext(lock.fileno())

    def test_unsupported_hosts_and_filesystems_do_not_find_compressor(self):
        with patch.object(compression.shutil, 'which') as which:
            with patch.object(compression.sys, 'platform', 'linux'), patch.object(compression, 'apfs') as probe:
                compression.compress_retained_netlists(self.directory, self.reservation)
                probe.assert_not_called()
            with patch.object(compression.sys, 'platform', 'darwin'), patch.object(compression, 'apfs', return_value=False):
                compression.compress_retained_netlists(self.directory, self.reservation)
            which.assert_not_called()

    def test_missing_tool_reports_installation(self):
        stderr = io.StringIO()
        with (patch.object(compression.sys, 'platform', 'darwin'),
              patch.object(compression, 'apfs', return_value=True),
              patch.object(compression.shutil, 'which', return_value=None),
              contextlib.redirect_stderr(stderr)):
            compression.compress_retained_netlists(self.directory, self.reservation)
        self.assertIn('brew install Dr-Emann/homebrew-tap/applesauce', stderr.getvalue())
        self.assertEqual(self.netlist.read_bytes(), self.contents)

    def test_distinct_attempts_cannot_stage_against_the_same_peak(self):
        second = self.directory/'second-attempt'
        second_netlist = second/'pipelinec/top/top.json'
        second_netlist.parent.mkdir(parents=True)
        second_netlist.write_bytes(self.contents)
        owner = self.directory/'.yardmaster/resources/abc-company/build-capacity.lock/owner.txt'
        owner.parent.mkdir(parents=True)
        start_free = 30_000_000_000
        required = 2 * compression.allocated(self.netlist.stat()) + 1024**2
        owner.write_text(json.dumps({
            'workspace': str(self.directory), 'decision': 'admitted',
            'host_available_bytes': start_free, 'peak_bytes': required,
        }))
        copies = []

        def stage(path, _applesauce, reservation, _lock_fd):
            reservation.check_scratch(path.parent, required)
            copies.append(path)
            with tempfile.TemporaryDirectory(dir=path.parent, prefix='.compress-') as stage_dir:
                if path == self.netlist:
                    # Contend before the first allocation is reflected in free space.
                    compression.compress_retained_netlists(second, second_reservation)
                shutil.copyfile(path, Path(stage_dir)/path.name)

        with (patch.object(storage_policy.Path, 'home', return_value=self.directory),
              patch.object(storage_policy.shutil, 'disk_usage', return_value=SimpleNamespace(free=start_free)),
              patch.object(compression.sys, 'platform', 'darwin'),
              patch.object(compression, 'apfs', return_value=True),
              patch.object(compression.shutil, 'which', return_value='applesauce'),
              patch.object(compression, 'compress_one', side_effect=stage),
              contextlib.redirect_stderr(io.StringIO()) as stderr):
            first_reservation = storage_policy.build_reservation(self.directory)
            second_reservation = storage_policy.build_reservation(self.directory)
            compression.compress_retained_netlists(self.directory, first_reservation)
            self.assertEqual(copies, [self.netlist])
            self.assertIn('another build is using the shared compression scratch', stderr.getvalue())
            self.assertEqual(list(self.top.iterdir()), [self.netlist])
            compression.compress_retained_netlists(second, second_reservation)
        self.assertEqual(copies, [self.netlist, second_netlist])
        self.assertEqual(list(second_netlist.parent.iterdir()), [second_netlist])

    @unittest.skipUnless(sys.platform == 'darwin', 'Darwin copy and allocation semantics required')
    def test_failed_compressor_keeps_original_and_removes_stage(self):
        with (patch.object(compression, 'apfs', return_value=True),
              patch.object(compression.shutil, 'which', return_value='/usr/bin/false'),
              contextlib.redirect_stderr(io.StringIO()) as stderr):
            before = self.netlist.stat()
            compression.compress_retained_netlists(self.directory, self.reservation)
        self.assertIn('could not compress', stderr.getvalue())
        self.assertEqual(list(self.top.iterdir()), [self.netlist])
        self.assertEqual(self.netlist.stat().st_ino, before.st_ino)
        self.assertEqual(self.netlist.read_bytes(), self.contents)

    @unittest.skipUnless(sys.platform == 'darwin', 'Darwin allocation semantics required')
    def test_selects_generated_netlists_only(self):
        sweep = self.top.parent/'sweep'
        sweep.mkdir()
        rtlil = sweep/'checkpoint.il'
        rtlil.write_bytes(b'module \\top\nend\n')
        (self.top/'timing.json').write_bytes(b'{"critical_paths":[]}')
        external = self.directory/'external'
        external.mkdir()
        (external/'outside.il').write_bytes(rtlil.read_bytes())
        (self.top/'external').symlink_to(external, target_is_directory=True)
        (self.top/'alias.il').symlink_to(rtlil)
        self.reservation.check_scratch.side_effect = ValueError('fixture scratch limit')
        with (patch.object(compression, 'apfs', return_value=True),
              patch.object(compression.shutil, 'which', return_value='applesauce'),
              contextlib.redirect_stderr(io.StringIO()) as stderr):
            compression.compress_retained_netlists(self.directory, self.reservation)
        failures = stderr.getvalue().splitlines()
        self.assertEqual(len(failures), 2)
        self.assertIn(str(rtlil), failures[0])
        self.assertIn(str(self.netlist), failures[1])

    @unittest.skipUnless(sys.platform == 'darwin' and shutil.which('applesauce'), 'Darwin and applesauce required')
    def test_named_build_uses_lease_peak_without_environment_setup(self):
        if not compression.apfs(self.top):
            self.skipTest('APFS required')
        owner = self.directory/'.yardmaster/resources/abc-company/build-capacity.lock/owner.txt'
        owner.parent.mkdir(parents=True)
        start_free = 30_000_000_000
        admitted = {'decision': 'admitted', 'workspace': str(targets.WORKSPACE.resolve()),
                    'host_available_bytes': start_free, 'peak_bytes': 8 * 1024**2}

        def build(_tool, directory, _recipe, _attempt):
            top = directory/'pipelinec/top'
            top.mkdir(parents=True)
            (top/'top.json').write_bytes(self.contents)
            (directory/'blink.bit').write_bytes(b'bit')

        # Some of the admitted peak has already been spent when the hook runs.
        current = SimpleNamespace(free=start_free - 1024**2)
        with (patch.object(storage_policy.Path, 'home', return_value=self.directory),
              patch.object(storage_policy.shutil, 'disk_usage', return_value=current),
              patch.object(fpgatool, 'BUILD_ROOT', self.directory/'build'),
              patch.object(targets, 'source_identity', return_value={'dirty': False}),
              patch.object(implementation, 'run_generic_named', side_effect=build),
              contextlib.redirect_stderr(io.StringIO()) as stderr):
            args = Namespace(target='examples/blink', board='basys3')
            owner.write_text(json.dumps(admitted))
            compressed = targets.build_legacy_target(fpgatool, args).parent/'pipelinec/top/top.json'
            self.assertTrue(compressed.stat().st_flags & compression.COMPRESSED)
            self.assertEqual(compressed.read_bytes(), self.contents)
            owner.write_text(json.dumps(dict(admitted, peak_bytes=2 * 1024**2)))
            original = targets.build_legacy_target(fpgatool, args).parent/'pipelinec/top/top.json'
        self.assertIn('needs', stderr.getvalue())
        self.assertIn('reserved scratch space', stderr.getvalue())
        self.assertFalse(original.stat().st_flags & compression.COMPRESSED)
        self.assertEqual(original.read_bytes(), self.contents)

    @unittest.skipUnless(sys.platform == 'darwin', 'Darwin copy semantics required')
    def test_interrupt_removes_stage_and_keeps_original(self):
        run = subprocess.run

        def interrupt_at_compressor(argv, **kwargs):
            if argv[0] == 'applesauce':
                raise KeyboardInterrupt
            return run(argv, **kwargs)

        before = self.netlist.stat()
        with (patch.object(compression.subprocess, 'run', side_effect=interrupt_at_compressor),
              self.reservation.lock_scratch() as lock_fd):
            with self.assertRaises(KeyboardInterrupt):
                compression.compress_one(self.netlist, 'applesauce', self.reservation, lock_fd)
        self.assertEqual(list(self.top.iterdir()), [self.netlist])
        self.assertEqual(self.netlist.stat().st_ino, before.st_ino)
        self.assertEqual(self.netlist.read_bytes(), self.contents)

    @unittest.skipUnless(sys.platform == 'darwin' and shutil.which('applesauce'), 'Darwin and applesauce required')
    def test_transparent_compression_preserves_bytes_and_metadata(self):
        if not compression.apfs(self.top):
            self.skipTest('APFS required')
        subprocess.run(['/usr/bin/xattr', '-w', 'user.test', 'value', self.netlist], check=True)
        subprocess.run(['/bin/chmod', '+a', 'everyone allow read', self.netlist], check=True)
        before = self.netlist.stat()
        original_metadata = compression.metadata(self.netlist, before)
        with self.reservation.lock_scratch() as lock_fd:
            compression.compress_one(self.netlist, shutil.which('applesauce'), self.reservation, lock_fd)
        after = self.netlist.stat()
        self.assertEqual(self.netlist.read_bytes(), self.contents)
        self.assertEqual(compression.metadata(self.netlist, after), original_metadata)
        self.assertLess(compression.allocated(after), compression.allocated(before))
        self.assertTrue(after.st_flags & compression.COMPRESSED)


if __name__ == '__main__':
    unittest.main()
