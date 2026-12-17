"""Real loopback HTTP -> real Python publication -> isolated broker -> mock board.

Requires Bun and the checked-in RFV2 assets. No production HOME, USB, camera,
PGC, T3, Nix build, or hardware loader is used by the fixture.
"""
import hashlib
import json
import os
from pathlib import Path
import secrets
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from tests.python.test_program_assets import MemoryFlash, pair
from compiler.program_assets import FONT_FILENAME, FILENAME, TYPE_NAMES, latest, MiniFileSystem

WORKSPACE = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(WORKSPACE / 'platform/lab_broker'))
from lab_broker.__main__ import request as broker_request


class ApplicationHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='r94-', dir='/tmp')
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.root = self.home / '.local/state/anana-lab-broker'
        self.lock = self.home / '.yardmaster/resources/abc-company/basys3.lock'
        self.recovery = self.lock.parent / 'raster-font-recovery.json'
        self.env = dict(os.environ, HOME=str(self.home), RASTER_HOST='127.0.0.1', PORT='0', RASTER_PYTHON=sys.executable)
        # Model a separately launched application service, not the T3 agent
        # running this integration test. Production mixed identities fail closed.
        for key in tuple(self.env):
            if key.startswith(('T3CODE_', 'T3_ACP_MCP_', 'CODEX_')) or key in ('PGC_SESSION_ID', 'ANANA_LAB_CLIENT_ID', 'ANANA_LAB_APPLICATION', 'RASTER_PUBLIC_ORIGIN', 'PYTHONPATH', 'PYTHONHOME'):
                self.env.pop(key, None)
        self.env['PYTHONDONTWRITEBYTECODE'] = '1'
        self.broker_dir = WORKSPACE / 'platform/lab_broker'
        self.broker_argv = [sys.executable, '-m', 'lab_broker', '--production']
        self.children = []
        self.addCleanup(self.stop_children)
        self.cli('cutover')
        self.broker = self.start(self.broker_argv + ['serve'], self.broker_dir)
        self.wait_for(lambda: self.root.joinpath('broker.sock').exists())
        self.cli('authorize')
        app = self.home / ('Library/Application Support/APPLEPIE' if sys.platform == 'darwin' else '.local/state/anana-applepie')
        self.keypath = app / 'fpga-applications/raster-engine.key'
        self.keypath.parent.mkdir(mode=0o700)
        self.key = secrets.token_hex(32)
        self.register()
        # Copy the maintained source tree, preserving the checked-in font symlink.
        self.workspace = self.home / 'workspace with spaces'
        ignore = shutil.ignore_patterns('build', '__pycache__', '.venv', 'node_modules', '.git', '.fpgatool')
        for part in ('projects/raster-engine', 'projects/font', 'platform/fpgatool', 'platform/lab_broker', 'platform/fpga_contracts', 'hardware/python'):
            shutil.copytree(WORKSPACE / part, self.workspace / part, symlinks=True, ignore=ignore)
        self.project = self.workspace / 'projects/raster-engine'
        host = self.workspace / 'platform/fpgatool/.venv/bin/python'
        host.parent.mkdir(parents=True)
        host.write_text('#!/bin/sh\nexec ' + shlex.quote(sys.executable) + ' ' + shlex.quote(str(self.project / 'fpga/fixtures/application_programmer.py')) + ' "$@"\n')
        host.chmod(0o700)
        (self.home / 'mock-hardware-only').touch()
        self.mode = self.home / 'mock-mode'; self.mode.write_text('normal')
        self.log = self.home / 'mock-hardware.log'
        mock_bin = self.home / 'bin'; mock_bin.mkdir()
        loader = mock_bin / 'openFPGALoader'
        loader.write_text('#!/bin/sh\nset -eu\nprintf "loader %s\\n" "$*" >> "$HOME/mock-hardware.log"\ncase "$*" in\n  "--board basys3 --detect") echo "IDCODE 0x362d093";;\n  "--board basys3 --bitstream "*) test -f "$HOME/.yardmaster/resources/abc-company/raster-font-recovery.json"; test "$(cat "$HOME/mock-mode")" != cold-failure || exit 1; echo "ir: 1 isc_done 1 isc_ena 0 init 1 done 1"; printf 65537 > "$HOME/mock-mailbox.json";;\n  *) exit 99;;\nesac\n')
        loader.chmod(0o700)
        self.env['PATH'] = str(mock_bin) + os.pathsep + self.env['PATH']
        bitstream = self.home / 'runtime.bit'; bitstream.write_bytes(b'mock qualified runtime')
        self.env.update(RASTER_RUNTIME_BITSTREAM=str(bitstream), RASTER_RUNTIME_BITSTREAM_SHA256=hashlib.sha256(bitstream.read_bytes()).hexdigest())
        flash = MemoryFlash()
        fs = MiniFileSystem(flash, start=0x240000, end=0x400000, sector_size=0x10000, legacy_start=0x220000)
        old = pair()
        for name, kind, data in ((FONT_FILENAME, 'font', old[1]), (FILENAME, 'scene', old[0])):
            fs.add(data, name, TYPE_NAMES[kind])
        (self.home / 'mock-flash.bin').write_bytes(flash.data)
        self.server = self.start([shutil.which('bun'), 'server.ts'], self.project)
        import select
        self.assertTrue(select.select([self.server.stdout], [], [], 10)[0], 'server did not announce port')
        line = self.server.stdout.readline().strip()
        self.assertTrue(line.startswith('Raster engine: http://localhost:'), line)
        self.origin = line.split('Raster engine: ', 1)[1].replace('localhost', '127.0.0.1')

    def start(self, argv, cwd):
        child = subprocess.Popen(argv, cwd=cwd, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.children.append(child)
        return child

    def stop_children(self):
        for child in reversed(self.children):
            if child.poll() is None:
                child.terminate()
            child.communicate(timeout=10)

    def wait_for(self, predicate):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if predicate(): return
            time.sleep(.02)
        self.fail('fixture did not become ready')

    def cli(self, command):
        subprocess.run(self.broker_argv + [command], cwd=self.broker_dir, env=self.env, check=True, capture_output=True, timeout=10)

    def broker_call(self, command, **fields):
        return broker_request(self.root, command, **fields)

    def register(self):
        path = self.keypath
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, 'w') as stream:
            stream.write(self.key)
        self.assertTrue(self.broker_call('register_app', app_name='raster-engine', app_key=self.key)['ok'])
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def upload(self, font='Anana-Regular-v2.bin', cold=False, headers=None):
        # Real editor shape/font schema, not precompiled bytes or a mocked HTTP handler.
        scene = dict(width=1920, height=1080, font=font, shapes=[], palette=['#000000'] + ['#ffffff'] * 63,
                     paletteEvents=[], texts=[], textBuffers={})
        request = Request(self.origin + '/api/fpga/program', data=json.dumps(dict(scene=scene, allowColdRestart=cold)).encode(),
                          headers={'Content-Type': 'application/json', 'Origin': self.origin} if headers is None else headers)
        try:
            response = urlopen(request, timeout=30)
        except HTTPError as error:
            response = error
        with response:
            data = response.read().decode()
            self.assertNotIn(self.key, data)
            return response.status, json.loads(data)

    def test_space_path_startup_simulation_and_export(self):
        for path in ('/', '/app.bundle.js', '/api/backends'):
            with urlopen(self.origin + path, timeout=10) as response:
                self.assertEqual(response.status, 200)
                self.assertTrue(response.read())
        scene = dict(width=640, height=480, shapes=[], palette=['#000000'] * 64,
                     paletteEvents=[], texts=[], textBuffers={})
        def post(path, payload):
            request = Request(self.origin + path, data=json.dumps(payload).encode(),
                              headers={'Content-Type': 'application/json', 'Origin': self.origin})
            with urlopen(request, timeout=30) as response:
                return json.load(response)
        result = post('/api/run', dict(scene=scene, backend='python'))
        self.assertEqual(len(result['scanlines']), 480)
        scene.update(width=1920, height=1080)
        result = post('/api/fpga/export', dict(scene=scene))
        self.assertTrue(result['ok'], result)
        self.assertTrue(Path(result['path']).resolve().is_relative_to(self.project.resolve()))
        with urlopen(self.origin + result['downloadUrl'], timeout=10) as response:
            self.assertEqual(response.read(), Path(result['path']).read_bytes())
        self.assertEqual(Path(result['path']).read_bytes()[:4], b'RDC2')
        self.assertEqual(self.hardware_log(), '')
        self.assert_released()

    def test_untrusted_http_requests_do_not_admit_hardware(self):
        port = self.origin.rsplit(':', 1)[1]
        foreign = 'untrusted.example:' + port
        for headers in (
            {'Host': foreign, 'Origin': 'http://' + foreign},
            {'Host': foreign, 'Origin': self.origin},
            {},
            {'Origin': 'null'},
            {'Origin': 'https://foreign.example', 'X-Forwarded-Host': '127.0.0.1:' + port},
        ):
            with self.subTest(headers=headers):
                status, data = self.upload(cold=True, headers={'Content-Type': 'application/json', **headers})
                self.assertEqual(status, 403, data)
                self.assert_released()
                self.assertEqual(self.hardware_log(), '')
        self.assertFalse(self.recovery.exists())
        self.assertEqual(self.activity_rows(), [])

    def assert_released(self):
        status = self.broker_call('status')
        self.assertIsNone(status['owner'], status)
        self.assertFalse(status['operation_unresolved'], status)
        self.assertFalse(self.lock.exists())
        self.assertEqual(status['waiting'], [])

    def hardware_log(self):
        return self.log.read_text() if self.log.exists() else ''

    def assert_pair(self, outcome, font):
        flash = MemoryFlash(); flash.data[:] = (self.home / 'mock-flash.bin').read_bytes()
        fs = MiniFileSystem(flash, start=0x240000, end=0x400000, sector_size=0x10000, legacy_start=0x220000)
        self.assertEqual(latest(fs, FILENAME, 'scene'), Path(outcome['path']).read_bytes())
        self.assertEqual(latest(fs, FONT_FILENAME, 'font'), (self.project / 'fonts' / font).read_bytes())

    def activity_rows(self):
        return [e for e in reversed(self.broker_call('history')['events']) if e['event'] == 'board_activity']

    def test_hot_cold_and_failed_cold_recovery(self):
        status, data = self.upload()
        self.assertEqual(status, 200, data); self.assertTrue(data['ok']); self.assertFalse(data['coldRestart'])
        self.assertIn('RELOAD', self.hardware_log()); self.assert_pair(data, 'Anana-Regular-v2.bin'); self.assert_released()
        font = 'ChiKareGo2-RFV2-v2.bin'
        # A text-free scene still uses the selected RFV2 layout for cold selection.
        before = (self.home / 'mock-flash.bin').read_bytes()
        status, data = self.upload(font)
        self.assertTrue(data['requiresColdRestart'], data); self.assertEqual((self.home / 'mock-flash.bin').read_bytes(), before)
        self.assert_released()
        self.mode.write_text('cold-failure')
        status, data = self.upload(font, cold=True)
        self.assertNotEqual(status, 200, data); self.assertTrue(self.recovery.exists()); self.assert_released()
        rows = self.activity_rows()
        failed_load = next(e for e in reversed(rows) if e['kind'] == 'configuration_sram' and e['outcome'] != 'attempted')
        self.assertIn(failed_load['outcome'], ('failed', 'uncertain'))
        committed = [e for e in rows if e['operation_id'] == failed_load['operation_id'] and e['kind'] == 'file_upload' and e['outcome'] == 'successful']
        # The text-free scene is byte-identical across font layouts.
        self.assertEqual({e['filename'] for e in committed}, {FONT_FILENAME})
        self.assertTrue(any(e['operation_id'] == failed_load['operation_id'] and e['filename'] == FILENAME and e['outcome'] == 'no_op' for e in rows))
        self.assertTrue(all(e['destination'] == 'Flash' and e['client']['client_id'].startswith('app:raster-engine:') for e in committed))
        self.assertNotIn(self.key, json.dumps(rows))
        count = self.hardware_log().count('loader --board basys3 --bitstream')
        self.mode.write_text('normal')
        status, data = self.upload(font)
        self.assertTrue(data['requiresColdRestart'], data); self.assertEqual(self.hardware_log().count('loader --board basys3 --bitstream'), count)
        self.assert_released()
        status, data = self.upload(font, cold=True)
        self.assertEqual(status, 200, data); self.assertTrue(data['coldRestart']); self.assertFalse(self.recovery.exists())
        self.assert_pair(data, font); self.assert_released()
        rows = self.activity_rows()
        activated = next(e for e in reversed(rows) if e['kind'] == 'runtime_activation' and e['outcome'] == 'successful')
        self.assertEqual(activated['evidence'], 'boot_ready')
        self.assertEqual({e['filename'] for e in rows if e['operation_id'] == activated['operation_id'] and e['outcome'] == 'no_op'}, {FONT_FILENAME, FILENAME})
        self.assertFalse(any(e['operation_id'] == activated['operation_id'] and e['kind'] == 'file_upload' and e['outcome'] == 'successful' for e in rows))
        self.assertNotIn(self.key, json.dumps(self.broker_call('history')))

    def test_busy_denied_revoked_and_definite_failure(self):
        status = self.broker_call('status')
        owner = self.broker_call('checkout', client_id='agent', display_name='Agent', checkout_epoch=status['checkout_epoch'], checkout_id=str(uuid4()))
        status, data = self.upload()
        self.assertEqual(status, 409); self.assertEqual(data['code'], 'app_queued', data); self.assertIn('busy', data['error']); self.assertEqual(self.hardware_log(), '')
        self.assertEqual(self.broker_call('status')['waiting'], [])
        self.broker_call('check_in', client_id='agent', lease_token=owner['lease_token'])
        self.cli('revoke')
        status, data = self.upload(); self.assertEqual(data['code'], 'unauthorized', data); self.assertEqual(self.hardware_log(), '')
        self.cli('authorize')
        path = self.keypath
        path.write_text(secrets.token_hex(32))
        status, data = self.upload(); self.assertEqual(status, 403); self.assertEqual(data['code'], 'app_credential_invalid', data)
        path.write_text(self.key); self.assertEqual(self.hardware_log(), '')
        self.broker_call('revoke_app', app_name='raster-engine')
        status, data = self.upload(); self.assertEqual(data['code'], 'app_revoked', data); self.assertEqual(self.hardware_log(), '')
        (self.keypath).unlink()
        status, data = self.upload(); self.assertEqual(status, 403); self.assertEqual(data['code'], 'app_credential_unavailable', data)
        self.key = secrets.token_hex(32); self.register()
        self.mode.write_text('read-failure')
        status, data = self.upload(); self.assertNotEqual(status, 200); self.assertIn('mock read failure', data['error']); self.assertIn('RELEASE', self.hardware_log()); self.assert_released()

    def test_uncertain_cleanup_survives_worker_exit(self):
        self.mode.write_text('uncertain')
        status, data = self.upload(); self.assertNotEqual(status, 200, data)
        status = self.broker_call('status')
        self.assertTrue(status['operation_unresolved'] and status['draining'], status)
        self.assertTrue(self.lock.exists())
        import applepie
        self.assertFalse(applepie.expire_board_lock(self.lock), 'executor exit must not expire application compatibility lock')
        before = self.hardware_log()
        status, data = self.upload(); self.assertNotEqual(status, 200); self.assertEqual(self.hardware_log(), before)
        self.assertTrue(self.broker_call('status')['operation_unresolved'])


if __name__ == '__main__':
    unittest.main()
