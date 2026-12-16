"""Real Bash/Zsh, real isolated broker, maintained CLI, mocked programmer only."""
import errno
import os
from pathlib import Path
import pty
import select
import shlex
import shutil
import signal
import subprocess
import sys
import time
import unittest
from uuid import uuid4

from lab_broker.__main__ import request
import test_cutover


class Terminal:
    def __init__(self, shell, cwd, env):
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.chdir(cwd)
            args = [shell, '--noprofile', '--norc', '-i'] if Path(shell).name == 'bash' else [shell, '-f', '-i']
            os.execve(shell, args, dict(env, PS1='TEST> ', PROMPT='TEST> ', TERM='dumb', BASH_SILENCE_DEPRECATION_WARNING='1'))
        self.command('true')

    def read_until(self, marker, seconds=15):
        out = bytearray()
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if not select.select([self.fd], [], [], .1)[0]:
                continue
            chunk = os.read(self.fd, 8192)
            if not chunk:
                break
            out.extend(chunk)
            if marker in out:
                return bytes(out).decode(errors='replace')
        raise AssertionError(f'terminal timed out: {out.decode(errors="replace")}')

    def command(self, command, *, confirm=None, expected=0, prompt=b'Type AUTHORIZE SHELL to confirm: '):
        marker = 'DONE' + uuid4().hex
        # Split the sentinel in the command so PTY input echo cannot match it.
        self.send(command + '; result=$?; printf "\\n%s%s:%s\\n" ' + marker[:10] + ' ' + marker[10:] + ' "$result"')
        if confirm is not None:
            self.read_until(prompt)
            self.send(confirm)
        text = self.read_until((marker + ':').encode())
        # Read the full result even if the marker and code arrived separately.
        if '\n' not in text.split(marker + ':')[-1]:
            text += self.read_until(b'\n')
        if int(text.split(marker + ':')[-1].splitlines()[0].strip()) != expected:
            raise AssertionError(text)
        return text

    def send(self, line):
        os.write(self.fd, (line + '\n').encode())

    def close(self):
        if self.fd is None:
            return
        try:
            self.send('exit')
            # Drain the terminal while the shell exits. Darwin can block
            # process teardown on terminal output until the master is closed.
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                if not select.select([self.fd], [], [], .05)[0]:
                    continue
                try:
                    if not os.read(self.fd, 8192):
                        break
                except OSError as exc:
                    if exc.errno != errno.EIO:
                        raise
                    break
        finally:
            os.close(self.fd)
            self.fd = None
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if os.waitpid(self.pid, os.WNOHANG)[0]:
                return
            time.sleep(.02)
        os.kill(self.pid, signal.SIGKILL)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if os.waitpid(self.pid, os.WNOHANG)[0]:
                return
            time.sleep(.02)
        raise AssertionError('terminal process did not exit after closing PTY')



class ShellTests(unittest.TestCase):
    # Reuse isolated production setup without inheriting its test cases.
    setUp = test_cutover.CutoverTests.setUp
    cli = test_cutover.CutoverTests.cli
    start = test_cutover.CutoverTests.start
    stop_children = test_cutover.CutoverTests.stop_children

    def fixture(self):
        self.cli('cutover')
        self.start()
        self.cli('authorize')
        env = self.env.copy()
        # Model an ordinary terminal, not a descendant of the test runner's
        # T3 agent environment. Negative tests below inject agent markers.
        for key in tuple(env):
            if key.startswith(('T3CODE_', 'T3_ACP_MCP_', 'CODEX_')) or key in ('PGC_SESSION_ID', 'ANANA_LAB_CLIENT_ID', 'BASH_ENV', 'ENV', 'PROMPT_COMMAND', 'ZDOTDIR'):
                env.pop(key, None)
        # Copy the real host sources into two independent checkout-shaped roots.
        # Nothing is mounted from the physical lab or the real home directory.
        source = Path(__file__).resolve().parents[3]
        roots = []
        for name in ('checkout-a', 'checkout-b'):
            root = self.home / name
            host = root / 'platform/fpgatool'
            shutil.copytree(source / 'platform/fpgatool', host, ignore=shutil.ignore_patterns('.venv', '.fpgatool', 'build', '__pycache__', 'tests', 'node_modules', '.git'))
            shutil.copytree(source / 'platform/lab_broker/lab_broker', root / 'platform/lab_broker/lab_broker', ignore=shutil.ignore_patterns('__pycache__'))
            shutil.copytree(source / 'platform/fpga_contracts', root / 'platform/fpga_contracts', ignore=shutil.ignore_patterns('__pycache__'))
            (root / 'fpga').symlink_to('platform/fpgatool/fpgatool.sh')
            (host / 'fixture.bit').write_bytes(b'mocked bitstream')
            (host / 'asset.bin').write_bytes(b'mocked asset')
            (host / '.venv/bin').mkdir(parents=True)
            (host / '.venv/bin/python').symlink_to(sys.executable)
            # Mock only the board evaluation, not CLI, admission or programmer orchestration.
            (root / 'platform/fpga_contracts/nix_boards.py').write_text('class BoardError(ValueError): pass\ndef board_config(workspace, name):\n    return ' + repr(dict(name='mock board', programmer=dict(type='openfpgaloader', board='basys3', load_mode='sram', program_mode='flash'), flash=dict(size_bytes=0x1000000, user_data_offset=0x400000, erase_block_bytes=0x10000))) + '\n')
            roots.append(root)
        bin_dir = self.home / 'bin'
        bin_dir.mkdir()
        self.log = self.home / 'mock-programmer.log'
        mock = bin_dir / 'openFPGALoader'
        mock.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$MOCK_LOG"\nprintf "ir: 1 isc_done 1 isc_ena 0 init 1 done 1\\nVerifying write\\nReading : [====] 100%%\\n"\n')
        mock.chmod(0o700)
        env.update(PATH=str(bin_dir) + os.pathsep + env['PATH'], MOCK_LOG=str(self.log))
        self.shell_env, self.roots = env, roots

    def terminal(self, name, root=None):
        executable = shutil.which(name)
        self.assertIsNotNone(executable, f'{name} is required for this integration suite')
        term = Terminal(executable, root or self.roots[0], self.shell_env)
        self.addCleanup(term.close)
        return term

    def status(self):
        return request(self.root, 'status')

    def test_bash_and_zsh_one_off_and_cross_checkout_shell_lifetime(self):
        self.fixture()
        for name in ('bash', 'zsh'):
            with self.subTest(shell=name):
                term = self.terminal(name)
                self.assertIn('shell_authorized: False', term.command('./fpga lease status'))
                self.assertIn('shell_not_authorized', term.command('./fpga load fixture.bit', expected=1))
                term.command('./fpga lease authorize-shell', confirm='NO', expected=1)
                term.command('./fpga lease authorize-shell', confirm='AUTHORIZE SHELL')
                self.assertIn('shell_authorized: True', term.command('./fpga lease status'))
                term.command('./fpga load fixture.bit')
                self.assertIsNone(self.status()['owner'])
                term.command('./fpga program-data platform/fpgatool/asset.bin')
                self.assertIsNone(self.status()['owner'])
                term.command('./fpga lease checkout --shell')
                owner = self.status()['owner']['client_id']
                self.assertTrue(owner.startswith('shell:'))
                term.command('./fpga load fixture.bit')
                term.command('cd ' + shlex.quote(str(self.roots[1])))
                self.assertIn('shell_checked_out: True', term.command('./fpga lease status'))
                term.command('./fpga load fixture.bit')
                self.assertEqual(self.status()['owner']['client_id'], owner)
                term.command('./fpga lease check-in')
                self.assertIsNone(self.status()['owner'])
                term.command('./fpga lease checkout --shell')
                term.close()
                self.assertIsNone(self.status()['owner'])
        lines = self.log.read_text().splitlines()
        self.assertEqual(len(lines), 8)
        self.assertEqual(sum('--file-type bin' in line and '-f' in line for line in lines), 2)
        self.assertFalse(self.lock.exists())

    def test_headless_programming_history_distinguishes_config_and_raw_data(self):
        self.fixture()
        term = self.terminal('bash')
        term.command('./fpga lease authorize-shell', confirm='AUTHORIZE SHELL')
        term.command('./fpga load fixture.bit')
        term.command('./fpga program fixture.bit')
        term.command('./fpga program-data platform/fpgatool/asset.bin')
        history = term.command('./fpga lease history')
        self.assertIn('board_activity', history)
        self.assertIn('configuration_flash', history)
        rows = [e for e in reversed(request(self.root, 'history')['events']) if e['event'] == 'board_activity']
        self.assertEqual([e['outcome'] for e in rows], ['attempted','successful'] * 3)
        self.assertEqual([e['kind'] for e in rows[::2]], ['configuration_sram','configuration_flash','raw_flash'])
        self.assertEqual([e['destination'] for e in rows[::2]], ['SRAM','Flash','Flash'])
        self.assertEqual([e['filename'] for e in rows[::2]], ['fixture.bit','fixture.bit','asset.bin'])
        self.assertEqual(len({e['activity_id'] for e in rows}), 3)
        self.assertTrue(all(e['client']['client_id'].startswith('shell-command:') for e in rows))
        self.assertIn('--verify', self.log.read_text().splitlines()[1])

    def test_separate_shells_and_agents_do_not_fallback(self):
        self.fixture()
        first, second = self.terminal('bash'), self.terminal('zsh')
        first.command('./fpga lease authorize-shell', confirm='AUTHORIZE SHELL')
        first.command('./fpga lease checkout --shell')
        self.assertIn('shell_not_authorized', second.command('./fpga lease checkout --shell', expected=1))
        second.command('./fpga lease authorize-shell', confirm='AUTHORIZE SHELL')
        self.assertIn('Queued', second.command('./fpga lease checkout --shell'))
        first.command('PGC_SESSION_ID=missing ./fpga load fixture.bit', expected=1)
        first.command('PGC_SESSION_ID= ./fpga load fixture.bit', expected=1)
        first.command('PGC_SESSION_ID=agent ./fpga lease checkout --shell', expected=1)
        first.command('PGC_SESSION_ID=agent ./fpga lease authorize-shell', expected=1)
        # A recognized but unverified native agent must not borrow this
        # authorized terminal's explicit lease or one-off checkout.
        for marker in ('T3CODE_THREAD_ID=', 'CODEX_THREAD_ID=fixture', 'T3_ACP_MCP_NODE=fixture'):
            for command in ('load fixture.bit', 'lease checkout --shell', 'lease authorize-shell'):
                first.command(marker + ' ./fpga ' + command, expected=1)
        self.assertFalse(self.log.exists())
        # A generic agent joins the same FIFO behind the second shell.
        first.command('PGC_SESSION_ID=agent ./fpga lease checkout --display-name Agent')
        first.command('./fpga lease check-in')
        self.assertIn('Queued', first.command('PGC_SESSION_ID=agent ./fpga lease checkout --display-name Agent'))
        second.command('./fpga lease checkout --shell')
        second.command('./fpga load fixture.bit')
        second.close()
        first.command('PGC_SESSION_ID=agent ./fpga lease checkout --display-name Agent')
        first.command('PGC_SESSION_ID=agent ./fpga load fixture.bit')
        first.command('PGC_SESSION_ID=agent ./fpga lease check-in')
        first.command('PGC_SESSION_ID=agent ./fpga load fixture.bit', expected=1)
        self.assertEqual(len(self.log.read_text().splitlines()), 2)
        self.assertIsNone(self.status()['owner'])
        # Noninteractive child with no agent ID cannot use an authorized shell.
        result = subprocess.run(['./fpga', 'load', 'fixture.bit'], cwd=self.roots[0], env=self.shell_env, capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('no client identity', result.stderr)
        self.assertEqual(len(self.log.read_text().splitlines()), 2)

    def test_stale_agent_and_revoked_shell_never_run_programmer(self):
        self.fixture()
        term = self.terminal('zsh')
        term.command('./fpga lease authorize-shell', confirm='AUTHORIZE SHELL')
        term.command('PGC_SESSION_ID=agent ./fpga lease checkout --display-name Agent')
        self.cli('revoke')
        self.cli('authorize')
        term.command('./fpga lease authorize-shell', confirm='AUTHORIZE SHELL')
        self.assertIn('stale_lease', term.command('PGC_SESSION_ID=agent ./fpga load fixture.bit', expected=1))
        self.assertFalse(self.log.exists())
        term.command('./fpga load fixture.bit')
        self.cli('revoke')
        self.cli('authorize')
        self.assertIn('shell_not_authorized', term.command('./fpga load fixture.bit', expected=1))
        self.assertEqual(len(self.log.read_text().splitlines()), 1)

    def test_software_dispatch_without_broker_or_credentials(self):
        # Exercise real argument parsing and command dispatch, replacing only
        # the expensive software implementations. No service is started.
        host = Path(__file__).resolve().parents[3] / 'platform/fpgatool'
        env = self.env.copy()
        env.pop('PGC_SESSION_ID', None)
        env.pop('ANANA_LAB_CLIENT_ID', None)
        script = """import sys
from unittest.mock import patch
import applepie, fpgatool
for args, target in ((['build', 'examples/blink.py'], 'cmd_build'),
                     (['test'], 'cmd_test'),
                     (['sim', 'examples/blink.py'], 'cmd_sim')):
    with patch.object(sys, 'argv', ['fpga', *args]), patch.object(fpgatool, target) as run, patch.object(applepie, 'request', side_effect=AssertionError('broker access')), patch.object(applepie, 'credentials', side_effect=AssertionError('credential access')), patch.object(applepie, 'terminal_identity', side_effect=AssertionError('terminal identity access')):
        assert fpgatool.main() == 0
        run.assert_called_once()
"""
        result = subprocess.run([sys.executable, '-B', '-c', script], cwd=host, env=env, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.app.exists())
        self.assertFalse(self.root.exists())
