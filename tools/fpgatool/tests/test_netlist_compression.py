"""Exercise the host compression boundary without a build or board."""

import contextlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import netlist_compression as compression


class NetlistCompressionTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.top = self.directory/'pipelinec/top'
        self.top.mkdir(parents=True)
        self.netlist = self.top/'top.json'
        self.contents = b'{"creator":"Yosys test","modules":{"top":{"data":"' + b'a' * 460000 + b'"}}}'
        self.netlist.write_bytes(self.contents)

    def test_unsupported_hosts_and_filesystems_do_not_find_compressor(self):
        with patch.object(compression.shutil, 'which') as which:
            with patch.object(compression.sys, 'platform', 'linux'), patch.object(compression, 'apfs') as probe:
                compression.compress_retained_netlists(self.directory)
                probe.assert_not_called()
            with patch.object(compression.sys, 'platform', 'darwin'), patch.object(compression, 'apfs', return_value=False):
                compression.compress_retained_netlists(self.directory)
            which.assert_not_called()

    def test_missing_tool_reports_installation(self):
        stderr = io.StringIO()
        with (patch.object(compression.sys, 'platform', 'darwin'),
              patch.object(compression, 'apfs', return_value=True),
              patch.object(compression.shutil, 'which', return_value=None),
              contextlib.redirect_stderr(stderr)):
            compression.compress_retained_netlists(self.directory)
        self.assertIn('brew install Dr-Emann/homebrew-tap/applesauce', stderr.getvalue())
        self.assertEqual(self.netlist.read_bytes(), self.contents)

    @unittest.skipUnless(sys.platform == 'darwin', 'Darwin copy and allocation semantics required')
    def test_failed_compressor_keeps_original_and_removes_stage(self):
        with (patch('qualification.capacity_guard'), patch.object(compression, 'apfs', return_value=True),
              patch.object(compression.shutil, 'which', return_value='/usr/bin/false'),
              patch.dict(os.environ, FPGATOOL_COMPRESSION_SCRATCH_BYTES=str(8*1024**2)),
              contextlib.redirect_stderr(io.StringIO()) as stderr):
            before = self.netlist.stat()
            compression.compress_retained_netlists(self.directory)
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
        with (patch.object(compression, 'apfs', return_value=True),
              patch.object(compression.shutil, 'which', return_value='applesauce'),
              patch.dict(os.environ, FPGATOOL_COMPRESSION_SCRATCH_BYTES='1'),
              patch('qualification.capacity_guard'),
              contextlib.redirect_stderr(io.StringIO()) as stderr):
            compression.compress_retained_netlists(self.directory)
        failures = stderr.getvalue().splitlines()
        self.assertEqual(len(failures), 2)
        self.assertIn(str(rtlil), failures[0])
        self.assertIn(str(self.netlist), failures[1])

    @unittest.skipUnless(sys.platform == 'darwin', 'Darwin allocation semantics required')
    def test_insufficient_reservation_does_not_copy(self):
        with patch('qualification.capacity_guard'), patch.object(compression.subprocess, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'reserved scratch space'):
                compression.compress_one(self.netlist, 'applesauce', None, 1, 0)
            run.assert_not_called()

    @unittest.skipUnless(sys.platform == 'darwin', 'Darwin copy semantics required')
    def test_interrupt_removes_stage_and_keeps_original(self):
        run = subprocess.run

        def interrupt_at_compressor(argv, **kwargs):
            if argv[0] == 'applesauce':
                raise KeyboardInterrupt
            return run(argv, **kwargs)

        before = self.netlist.stat()
        with patch('qualification.capacity_guard'), patch.object(compression.subprocess, 'run', side_effect=interrupt_at_compressor):
            with self.assertRaises(KeyboardInterrupt):
                compression.compress_one(self.netlist, 'applesauce', None, 8*1024**2, 0)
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
        with patch('qualification.capacity_guard'):
            compression.compress_one(self.netlist, shutil.which('applesauce'), None, 8*1024**2, 0)
        after = self.netlist.stat()
        self.assertEqual(self.netlist.read_bytes(), self.contents)
        self.assertEqual(compression.metadata(self.netlist, after), original_metadata)
        self.assertLess(compression.allocated(after), compression.allocated(before))
        self.assertTrue(after.st_flags & compression.COMPRESSED)


if __name__ == '__main__':
    unittest.main()
