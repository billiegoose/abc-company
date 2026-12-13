"""Real operator terminal and registration CLI in a disposable lab home."""
import json
import os
import stat
import subprocess
import unittest

import test_shell
from lab_broker.__main__ import request


class ApplicationCliTests(unittest.TestCase):
    setUp = test_shell.ShellTests.setUp
    cli = test_shell.ShellTests.cli
    start = test_shell.ShellTests.start
    stop_children = test_shell.ShellTests.stop_children
    fixture = test_shell.ShellTests.fixture
    terminal = test_shell.ShellTests.terminal
    status = test_shell.ShellTests.status

    def test_operator_registration_revocation_rotation_and_private_storage(self):
        self.fixture()
        term = self.terminal('zsh')
        keypath = self.app / 'fpga-applications/raster-engine.key'
        register = './fpga lease register-app raster-engine'
        revoke = './fpga lease revoke-app raster-engine'
        register_prompt = b'Type REGISTER APP to confirm raster-engine: '
        revoke_prompt = b'Type REVOKE APP to confirm raster-engine: '
        term.command(register, confirm='NO', prompt=register_prompt, expected=1)
        self.assertFalse(keypath.exists())
        output = term.command(register, confirm='REGISTER APP', prompt=register_prompt)
        key = keypath.read_text()
        self.assertRegex(key, r'^[0-9a-f]{64}$')
        self.assertEqual(stat.S_IMODE(keypath.stat().st_mode), 0o600)
        self.assertNotIn(key, output)
        self.assertIn('raster-engine: registered', term.command('./fpga lease list-apps'))
        term.command(register, confirm='REGISTER APP', prompt=register_prompt)
        self.assertEqual(keypath.read_text(), key)
        for env in (self.shell_env, dict(self.shell_env, PGC_SESSION_ID='agent')):
            proc = subprocess.run(['./fpga', 'lease', 'register-app', 'unapproved'], cwd=self.roots[0], env=env,
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((keypath.parent / 'unapproved.key').exists())
        term.command(revoke, confirm='NO', prompt=revoke_prompt, expected=1)
        self.assertEqual(keypath.read_text(), key)
        term.command(revoke, confirm='REVOKE APP', prompt=revoke_prompt)
        self.assertFalse(keypath.exists())
        self.assertIn('raster-engine: revoked', term.command('./fpga lease list-apps'))
        # Simulate interruption after broker revocation but before local deletion.
        fd = os.open(keypath, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as stream:
            stream.write(key)
        term.command(register, confirm='REGISTER APP', prompt=register_prompt)
        self.assertNotEqual(keypath.read_text(), key)
        for data in (request(self.root, 'status'), request(self.root, 'history'), request(self.root, 'list_apps')):
            self.assertNotIn(key, json.dumps(data))
            self.assertNotIn(keypath.read_text(), json.dumps(data))
        self.assertIsNone(self.status()['owner'])
