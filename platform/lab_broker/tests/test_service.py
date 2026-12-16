import json
import os
from pathlib import Path
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from uuid import uuid4

from lab_broker.__main__ import request
from lab_broker.storage import Store


class SecurityTests(unittest.TestCase):
    def test_permissions_types_symlinks_and_hardlinks(self):
        for name in ('authority.lock', 'admin.key', 'journal.sqlite3', 'journal.sqlite3-journal', 'broker.sock'):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                target = root / 'target'
                target.write_text('do not follow')
                (root / name).symlink_to(target)
                with self.assertRaises((ValueError, OSError)):
                    Store(root)
                self.assertEqual(target.read_text(), 'do not follow')
        for mode in (0o755, 0o770):
            with tempfile.TemporaryDirectory() as temp:
                os.chmod(temp, mode)
                with self.assertRaises(ValueError):
                    Store(temp)
        for name in ('authority.lock', 'admin.key', 'journal.sqlite3'):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                path = root / name
                path.write_text('unsafe')
                path.chmod(0o644)
                with self.assertRaises(ValueError):
                    Store(root)
                path.chmod(0o600)
                os.link(path, root / 'other-link')
                with self.assertRaises(ValueError):
                    Store(root)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'namespace'
            path.symlink_to(temp, target_is_directory=True)
            with self.assertRaises(ValueError):
                Store(path)

    def test_foreign_ownership_rejected(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as temp:
            with patch('lab_broker.storage.os.getuid', return_value=os.getuid() + 1):
                with self.assertRaises(ValueError):
                    Store(temp)

    def test_lock_does_not_unlink_and_independent_namespaces(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'one'
            first = Store(root)
            try:
                inode = (root / 'authority.lock').stat().st_ino
                with self.assertRaises(BlockingIOError):
                    Store(root)
                other = Store(Path(temp) / 'two')
                other.close()
                self.assertEqual((root / 'authority.lock').stat().st_ino, inode)
            finally:
                first.close()
            reopened = Store(root)
            reopened.close()
            self.assertEqual((root / 'authority.lock').stat().st_ino, inode)

    def test_corrupt_database_and_key_fail_closed(self):
        for name in ('journal.sqlite3', 'admin.key'):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / name
                path.write_bytes(b'corrupt')
                path.chmod(0o600)
                with self.assertRaises((ValueError, sqlite3.Error)):
                    Store(temp)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        # Short socket paths also work under Darwin's 104-byte sockaddr limit.
        self.tmp = tempfile.TemporaryDirectory(prefix='lab-', dir='/tmp')
        self.root = Path(self.tmp.name) / 'state'
        self.children = []
        self.start()

    def tearDown(self):
        for child in self.children:
            if child.poll() is None:
                child.terminate()
            child.communicate(timeout=5)
        self.tmp.cleanup()

    def spawn(self):
        child = subprocess.Popen([sys.executable, '-m', 'lab_broker', '--state-dir', str(self.root), 'serve'],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.children.append(child)
        return child

    def start(self):
        self.child = self.spawn()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if self.child.poll() is not None:
                self.fail(self.child.communicate()[1].decode())
            try:
                return request(self.root, 'status')
            except (OSError, ValueError):
                time.sleep(.01)
        self.fail('temporary broker failed to start')

    def send(self, payload):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as wire:
            wire.settimeout(3)
            wire.connect(str(self.root / 'broker.sock'))
            wire.sendall(payload)
            wire.shutdown(socket.SHUT_WR)
            data = bytearray()
            while b'\n' not in data:
                part = wire.recv(4096)
                if not part:
                    break
                data.extend(part)
            return json.loads(data)

    def call(self, command, **fields):
        return self.send(json.dumps(dict(version=1, command=command, **fields)).encode() + b'\n')

    def test_admin_cli_and_namespace_permissions(self):
        for command in ('status', 'authorize', 'history', 'revoke'):
            run = subprocess.run([sys.executable, '-m', 'lab_broker', '--state-dir', str(self.root), command],
                                 capture_output=True, text=True, timeout=5)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertTrue(json.loads(run.stdout)['ok'])
            self.assertNotIn((self.root / 'admin.key').read_text(), run.stdout)
        self.assertEqual(stat.S_IMODE(self.root.stat().st_mode), 0o700)
        for path in self.root.iterdir():
            self.assertEqual(stat.S_IMODE(path.lstat().st_mode), 0o600, path.name)

    def test_simultaneous_start_loser_cannot_replace_socket(self):
        epoch = request(self.root, 'status')['checkout_epoch']
        inode = (self.root / 'broker.sock').stat().st_ino
        contenders = [self.spawn() for _ in range(3)]
        for contender in contenders:
            out, err = contender.communicate(timeout=5)
            self.assertNotEqual(contender.returncode, 0)
        self.assertEqual((self.root / 'broker.sock').stat().st_ino, inode)
        self.assertEqual(request(self.root, 'status')['checkout_epoch'], epoch)

    def test_protocol_rejects_malformed_and_oversized_frames_without_crash(self):
        for data in (b'{}\n', b'[]\n', b'{bad}\n', b'{}', b'{}\n{}\n',
                     b' ' * 8193 + b'\n', b'{"version":1,"command":[]}\n'):
            with self.subTest(data=data[:50]):
                self.assertEqual(self.send(data)['code'], 'invalid_request')
        self.assertEqual(self.call('authorize', admin_token='\u2603')['code'], 'unauthorized_admin')
        self.assertTrue(request(self.root, 'status')['ok'])

    def test_crash_after_admission_preserves_interlock_and_stale_socket(self):
        request(self.root, 'authorize')
        epoch = request(self.root, 'status')['checkout_epoch']
        checkout = dict(client_id='generic-client', display_name='Generic client',
                        checkout_id=str(uuid4()), checkout_epoch=epoch)
        lease = self.call('checkout', **checkout)['lease_token']
        self.call('begin_operation', client_id='generic-client', lease_token=lease,
                  sequence=1, budget_seconds=60)
        self.child.kill()
        self.child.communicate(timeout=5)
        self.assertTrue((self.root / 'broker.sock').exists())
        status = self.start()
        self.assertTrue(status['operation_unresolved'])
        self.assertFalse(status['authorized'])
        self.assertNotEqual(status['checkout_epoch'], epoch)
        request(self.root, 'authorize')
        checkout['checkout_epoch'] = status['checkout_epoch']
        self.assertEqual(self.call('checkout', **checkout)['code'], 'operation_unresolved')
        events = request(self.root, 'history')['events']
        self.assertEqual(sum(e['event'] == 'operation_admitted' for e in events), 1)
        self.assertEqual(sum(e['event'] == 'operation_interrupted' for e in events), 1)
        self.child.terminate()
        self.child.communicate(timeout=5)
        self.assertFalse((self.root / 'broker.sock').exists())

    def test_disconnected_admission_reply_can_be_retried(self):
        request(self.root, 'authorize')
        checkout = dict(client_id='executor', display_name='Executor', checkout_id=str(uuid4()),
                        checkout_epoch=request(self.root, 'status')['checkout_epoch'])
        lease = self.call('checkout', **checkout)['lease_token']
        fields = dict(client_id='executor', lease_token=lease, sequence=1, budget_seconds=60)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as wire:
            wire.connect(str(self.root / 'broker.sock'))
            wire.sendall(json.dumps(dict(version=1, command='begin_operation', **fields)).encode() + b'\n')
            # Close before reading, so the committed admission reply is lost.
        retry = self.call('begin_operation', **fields)
        self.assertTrue(retry['ok'])
        self.assertEqual(retry, self.call('begin_operation', **fields))
        events = request(self.root, 'history')['events']
        self.assertEqual(sum(e['event'] == 'operation_admitted' for e in events), 1)

    def test_complete_history_cursor_survives_restart_and_live_append(self):
        for _ in range(55):
            request(self.root, 'authorize')
            request(self.root, 'revoke')
        for bad in (None, True, -1, 2**63, '0', 1.5):
            self.assertEqual(self.call('history_page', after=bad)['code'], 'invalid_request')
        self.assertEqual(self.call('history_page')['code'], 'invalid_request')
        first = self.call('history_page', after=0)
        self.assertEqual(len(first['events']), 50)
        self.assertTrue(first['has_more'])
        self.assertEqual(first, self.call('history_page', after=0))
        self.child.terminate(); self.child.communicate(timeout=5)
        self.start()
        request(self.root, 'authorize')
        cursor, rows = first['next_cursor'], list(first['events'])
        while True:
            page = self.call('history_page', after=cursor)
            rows.extend(page['events']); cursor = page['next_cursor']
            if not page['has_more']: break
        self.assertEqual(len(rows), 111)
        self.assertEqual(len({e['event_id'] for e in rows}), len(rows))
        self.assertEqual(list(reversed(rows))[:100], self.call('history')['events'])
        self.assertEqual(self.call('history_page', after=cursor)['events'], [])
        request(self.root, 'revoke')
        self.assertEqual([e['event'] for e in self.call('history_page', after=cursor)['events']], ['revoke'])

    def test_storage_failure_terminates_authority(self):
        # A namespace permission violation after startup must stop admission.
        (self.root / 'admin.key').chmod(0o644)
        self.child.communicate(timeout=5)
        self.assertNotEqual(self.child.returncode, 0)
        self.assertFalse((self.root / 'broker.sock').exists())


if __name__ == '__main__':
    unittest.main()
