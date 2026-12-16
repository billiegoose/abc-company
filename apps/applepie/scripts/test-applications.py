#!/usr/bin/env python3
"""Native application administration and CLI interoperability in a disposable home."""
import fcntl
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
import unittest

APP = Path(__file__).resolve().parents[1]
BROKER = APP.parents[1] / 'platform/lab_broker'
sys.path[:0] = [str(BROKER), str(BROKER / 'tests')]
from lab_broker.__main__ import request
import test_shell


class Applications(unittest.TestCase):
    def setUp(self):
        test_shell.ShellTests.setUp(self)
        self.env["PYTHONPATH"] = str(BROKER)

    cli = test_shell.ShellTests.cli
    start = test_shell.ShellTests.start
    stop_children = test_shell.ShellTests.stop_children
    fixture = test_shell.ShellTests.fixture
    terminal = test_shell.ShellTests.terminal
    status = test_shell.ShellTests.status

    def native(self, action, name=None, *, error=None, state=None):
        args = [str(self.executable), str(state or self.root), str(self.app), action]
        if name is not None:
            args.append(name)
        result = subprocess.run(args, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 1 if error else 0, result.stdout + result.stderr)
        if error:
            self.assertIn(error, result.stdout)
        return result.stdout

    def test_native_and_cli_lifecycle(self):
        self.fixture()
        self.cli('revoke')  # Registration must work while checkout is locked.
        term = self.terminal('zsh')
        directory = self.app / 'fpga-applications'
        name = 'arbitrary-app-42'
        path = directory / (name + '.key')
        self.assertEqual(self.native('list'), '')
        for invalid in ('', 'Upper', '1app', '../app', 'app\n', 'é', 'a' * 49):
            self.native('register', invalid, error='1–48 lowercase ASCII')
        self.assertFalse(directory.exists())
        self.native('register', name)
        key = path.read_bytes()
        self.assertRegex(key, rb'^[0-9a-f]{64}$')
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)
        self.assertIn(name + ':registered:present', self.native('list'))
        self.native('register', name)
        self.assertTrue(path.read_bytes() == key)
        self.assertIn(name + ': registered', term.command('./fpga lease list-apps'))
        term.command('./fpga lease register-app ' + name, confirm='REGISTER APP',
                     prompt=f'Type REGISTER APP to confirm {name}: '.encode())
        self.assertTrue(path.read_bytes() == key)
        # CLI revocation of native registration, and CLI registration read by native.
        term.command('./fpga lease revoke-app ' + name, confirm='REVOKE APP',
                     prompt=f'Type REVOKE APP to confirm {name}: '.encode())
        self.assertFalse(path.exists())
        self.assertIn(name + ':revoked:missing', self.native('list'))
        term.command('./fpga lease register-app ' + name, confirm='REGISTER APP',
                     prompt=f'Type REGISTER APP to confirm {name}: '.encode())
        current = path.read_bytes()
        self.assertTrue(current != key)
        self.assertIn(name + ':registered:present', self.native('list'))
        # Retired leftover must not overwrite a different active registration.
        path.write_bytes(key)
        self.native('register', name, error='Already registered with a different credential')
        self.assertTrue(path.read_bytes() == key)
        path.unlink()
        self.assertIn(name + ':registered:missing', self.native('list'))
        self.native('register', name, error='Active registration has a missing')
        self.assertFalse(path.exists())
        fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(b'partial')
        self.native('register', name, error='Active registration has a missing')
        self.assertTrue(path.read_bytes() == b'partial')
        path.write_bytes(b'a' * 64 if current != b'a' * 64 else b'b' * 64)
        self.native('register', name, error='Already registered')
        self.native('revoke', name)
        self.assertFalse(path.exists())
        self.assertIn(name + ': revoked', term.command('./fpga lease list-apps'))
        # Interrupted revocation leaves a retired key; registration rotates it.
        fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(current)
        self.native('register', name)
        replacement = path.read_bytes()
        self.assertTrue(replacement not in (current, key))
        # CLI and native honor the identical cross-process credential lock.
        with (directory / 'application-admin.lock').open('rb') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.native('revoke', name, error='Another operator')
        self.assertTrue(path.read_bytes() == replacement)
        self.native('list', error='Cannot read application registrations', state=self.home / 'absent')
        self.native('revoke', name, error='Broker unavailable or reply uncertain', state=self.home / 'absent')
        self.assertTrue(path.read_bytes() == replacement)
        self.assertIn(name + ':registered:present', self.native('list'))
        self.native('revoke', 'unknown-app', error='no registration')
        # Unlink failure after durable broker revocation; retry completes cleanup.
        path.unlink()
        path.mkdir()
        self.native('revoke', name, error='local credential cleanup failed')
        self.assertIn(name + ':revoked:unsafe', self.native('list'))
        path.rmdir()
        self.native('revoke', name)
        self.assertIn(name + ':revoked:missing', self.native('list'))
        # Unsafe symlink is not followed or replaced.
        path.symlink_to(directory / 'other.key')
        self.native('register', name, error='storage is inaccessible or unsafe')
        self.assertTrue(path.is_symlink())
        path.unlink()
        self.assertFalse(list(directory.glob('.app-key-*')))
        self.native('register', 'a' * 48)
        admin = (self.root / 'admin.key').read_bytes()
        for command in ('status', 'history', 'list_apps'):
            wire = json.dumps(request(self.root, command)).encode()
            self.assertTrue(all(secret not in wire for secret in (key, current, replacement, admin)))
        for command in ('list_apps', 'register_app', 'revoke_app'):
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as wire:
                wire.settimeout(5)
                wire.connect(str(self.root / 'broker.sock'))
                wire.sendall(json.dumps(dict(version=1, command=command, app_name=name, app_key='a' * 64)).encode() + b'\n')
                with wire.makefile('rb') as stream:
                    self.assertEqual(json.loads(stream.readline())['code'], 'unauthorized_admin')
        status = self.status()
        self.assertFalse(status['authorized'] or status['operation_unresolved'] or status['waiting'])
        self.assertIsNone(status['owner'])
        self.assertFalse(self.log.exists())

    def test_administrative_failures_preserve_credentials(self):
        self.fixture()
        self.cli('revoke')
        name = 'failure-check'
        self.native('register', name)
        path = self.app / 'fpga-applications' / (name + '.key')
        key = path.read_bytes()
        admin_path = self.root / 'admin.key'
        admin = admin_path.read_bytes()
        try:
            admin_path.write_bytes(b'a' * 64 if admin != b'a' * 64 else b'b' * 64)
            self.native('revoke', name, error='rejected administrative access')
            self.assertEqual(path.read_bytes(), key)
            self.native('list', error='Cannot read application registrations')
            admin_path.unlink()
            self.native('revoke', name, error='Broker unavailable or reply uncertain')
            self.assertEqual(path.read_bytes(), key)
        finally:
            fd = os.open(admin_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'wb') as stream:
                stream.write(admin)
        self.assertIn(name + ':registered:present', self.native('list'))
        self.native('register', 'offline-app', state=self.home / 'absent',
                    error='Broker unavailable or reply uncertain')
        self.assertFalse((path.parent / 'offline-app.key').exists())
        path.chmod(0o644)
        self.assertIn(name + ':registered:unsafe', self.native('list'))
        self.native('register', name, error='storage is inaccessible or unsafe')
        self.assertEqual(path.read_bytes(), key)
        path.chmod(0o600)
        self.native('revoke', name)
        self.assertFalse(self.status()['authorized'])
        self.assertFalse(self.log.exists())


def main():
    subprocess.run(['swift', 'build', '--jobs', '2'], cwd=APP, check=True)
    binary = Path(subprocess.check_output(['swift', 'build', '--show-bin-path'], cwd=APP, text=True).strip())
    with tempfile.TemporaryDirectory(prefix='app101-', dir='/tmp') as temp:
        Applications.executable = Path(temp) / 'native'
        subprocess.run(['swiftc', '-parse-as-library', '-I', str(binary / 'Modules'),
                        str(APP / 'tests-support/ApplicationAdminSmoke.swift'),
                        *map(str, sorted((binary / 'ApplePieCore.build').glob('*.swift.o'))),
                        '-o', str(Applications.executable)], check=True)
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(Applications)
        if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
            sys.exit(1)


if __name__ == '__main__':
    main()
