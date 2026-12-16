"""Exercise real production-mode transitions in an isolated home, never the lab."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from uuid import uuid4

from lab_broker.__main__ import request
from lab_broker.production import install_fence, legacy_exclusion


class CutoverTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='lab92-', dir='/tmp')
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.env = dict(os.environ, HOME=str(self.home), PGC_SESSION_ID='test-client')
        self.env.pop('T3CODE_THREAD_ID', None)
        self.app = self.home / ('Library/Application Support/APPLEPIE' if sys.platform == 'darwin' else '.local/state/anana-applepie')
        self.root = self.home / '.local/state/anana-lab-broker'
        self.lock = self.home / '.yardmaster/resources/abc-company/basys3.lock'
        self.marker = self.app / 'operation-unresolved'
        self.argv = [sys.executable, '-m', 'lab_broker', '--production']
        self.children = []
        self.addCleanup(self.stop_children)

    def cli(self, command, ok=True):
        result = subprocess.run(self.argv + [command], env=self.env, capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result

    def start(self):
        child = subprocess.Popen(self.argv + ['serve'], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.children.append(child)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if child.poll() is not None:
                self.fail(child.communicate()[1].decode())
            try:
                request(self.root, 'status')
                return child
            except (OSError, ValueError):
                time.sleep(.02)
        self.fail('isolated service did not start')

    def stop_children(self):
        for child in self.children:
            if child.poll() is None:
                child.terminate()
            child.communicate(timeout=5)

    def test_live_legacy_authority_and_unresolved_markers_refuse_cutover(self):
        self.app.mkdir(mode=0o700, parents=True)
        fd = os.open(self.app / 'capture.lock', os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.cli('cutover', False)
            self.cli('serve', False)
        finally:
            os.close(fd)
        self.marker.write_text('legacy recovery evidence')
        self.cli('cutover', False)
        self.assertEqual(self.marker.read_text(), 'legacy recovery evidence')
        self.marker.unlink()
        self.lock.mkdir(parents=True)
        self.cli('cutover', False)
        self.assertTrue(self.lock.is_dir())
        self.lock.rmdir()
        self.cli('cutover')
        self.assertTrue(self.marker.is_dir())
        self.cli('cutover', False)

    def test_headless_maintained_client_and_safe_rollback(self):
        self.cli('serve', False)
        self.cli('cutover')
        self.start()
        self.cli('authorize')
        # Exercise the actual FPGA client, including credential storage and
        # compatibility reservation. No USB, UART, camera or Swift process.
        host = Path(__file__).resolve().parents[3] / 'platform/fpgatool'
        script = '''from argparse import Namespace
import applepie
applepie.lease_command(Namespace(action='checkout', thread_id='mock-thread', display_name='Mock FPGA'))
with applepie.operation(30):
    assert applepie.remaining(required=True) > 0
    print('bounded mock operation')
applepie.lease_command(Namespace(action='check-in'))
'''
        result = subprocess.run([sys.executable, '-c', script], cwd=host, env=self.env, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('bounded mock operation', result.stdout)
        self.assertFalse(self.lock.exists())
        self.assertFalse((self.app / 'capture.sock').exists())
        status = request(self.root, 'status')
        self.assertIsNone(status['owner'])
        self.assertFalse(status['operation_unresolved'])
        self.cli('rollback', False)
        self.cli('revoke')
        epoch = status['checkout_epoch']
        self.stop_children()
        self.assertTrue(self.marker.is_dir())
        self.start()
        status = request(self.root, 'status')
        self.assertFalse(status['authorized'])
        self.assertNotEqual(status['checkout_epoch'], epoch)
        self.stop_children()
        self.cli('rollback')
        self.assertFalse(self.marker.exists())
        self.cli('serve', False)

    def test_rollback_rejects_stopped_but_authorized_state(self):
        self.cli('cutover')
        self.start()
        self.cli('authorize')
        self.stop_children()
        self.cli('rollback', False)
        self.assertTrue(self.marker.is_dir())
