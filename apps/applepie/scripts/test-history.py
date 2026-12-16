#!/usr/bin/env python3
"""Headless mock clients -> durable broker -> compiled native history reader.

No physical device, production namespace, or real camera is accessed.
"""
import json
import os
import pty
import signal
import sqlite3
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

APP = Path(__file__).resolve().parents[1]
BROKER = APP.parents[1] / 'platform/lab_broker'
sys.path.insert(0, str(BROKER))
from lab_broker.__main__ import request
from lab_broker.process import inspect, client_id


def main():
    subprocess.run(['swift', 'build', '--jobs', '2'], cwd=APP, check=True)
    binary = Path(subprocess.check_output(['swift', 'build', '--show-bin-path'], cwd=APP, text=True).strip())
    with tempfile.TemporaryDirectory(prefix='history96-', dir='/tmp') as temp:
        root = Path(temp); state = root / 'state'; executable = root / 'reader'
        subprocess.run(['swiftc', '-parse-as-library', '-I', str(binary / 'Modules'),
                        str(APP / 'tests-support/HistorySmoke.swift'),
                        *map(str, sorted((binary / 'ApplePieCore.build').glob('*.swift.o'))),
                        '-o', str(executable)], check=True)
        projection = root / 'projection-tests'
        subprocess.run(['swiftc', '-parse-as-library', '-I', str(binary / 'Modules'),
                        str(APP / 'tests-support/HistoryProjectionSmoke.swift'),
                        *map(str, sorted((binary / 'ApplePieCore.build').glob('*.swift.o'))),
                        '-o', str(projection)], check=True)
        subprocess.run([str(projection)], check=True)
        children = []
        def start(argv, **kw):
            child = subprocess.Popen(argv, **kw); children.append(child); return child
        def call(command, **fields):
            return request(state, command, **fields)
        def service():
            child = start([sys.executable, '-m', 'lab_broker', '--state-dir', str(state), 'serve'], cwd=BROKER)
            for _ in range(200):
                assert child.poll() is None
                try:
                    call('status'); return child
                except (OSError, ValueError): time.sleep(.025)
            raise AssertionError('broker startup')
        def checkout(client, **fields):
            return dict(client_id=client, display_name=client, checkout_id=str(uuid4()),
                        checkout_epoch=call('status')['checkout_epoch'], **fields)
        def lease(checkout, **fields):
            return dict(client_id=checkout['client_id'], lease_token=call('checkout', **checkout, **fields)['lease_token'])
        def op(owner, seq=1):
            return dict(**owner, operation_token=call('begin_operation', **owner, sequence=seq, budget_seconds=60)['operation_token'])
        def activity(operation, kind, filename, outcome=None, evidence=None):
            fields = dict(**operation, activity_id=str(uuid4()))
            assert call('begin_activity', **fields, kind=kind, filename=filename)['ok']
            if outcome:
                assert call('end_activity', **fields, outcome=outcome, evidence=evidence)['ok']
        try:
            daemon = service(); call('authorize')
            key = secrets.token_hex(32)
            assert call('register_app', app_name='raster-engine', app_key=key)['ok']
            agent = checkout('agent', t3=dict(thread_id='fixture-thread', display_name='Fixture agent', provider='pgc', environment_id='fixture-env'))
            owner = lease(agent)
            # Real process identity for a synthetic registered app.
            app = checkout('app:raster-engine:' + uuid4().hex, app_key=key, app_process=inspect(os.getpid()).ref)
            ticket = call('checkout', **app)['ticket']
            camera = call('begin_capture', **owner)
            assert camera['ok']
            assert call('begin_operation', **owner, sequence=1, budget_seconds=60)['code'] == 'operation_in_progress'
            assert call('finish_operation', **owner, operation_token=camera['operation_token'])['ok']
            assert call('check_in', **owner)['ok']
            app_owner = lease(app, ticket=ticket); work = op(app_owner)
            cursor = 0
            while True:
                page = call('history_page', after=cursor); cursor = page['next_cursor']
                if not page['has_more']: break
            # Force the upload start onto row 50 and completion onto the next page.
            for _ in range((49 - cursor) % 50): call('authorize')
            activity(work, 'file_upload', 'scene.bin', 'successful', 'content_commit')
            activity(work, 'file_upload', 'font.bin', 'no_op', 'already_current')
            activity(work, 'runtime_activation', 'scene.bin', 'failed', 'rejected_or_failed')
            assert call('finish_operation', **work)['ok']; assert call('check_in', **app_owner)['ok']
            # Real shell process identity, no real terminal access or hardware.
            shell_pid, shell_fd = pty.fork()
            if shell_pid == 0:
                os.execl('/bin/bash', 'bash', '--noprofile', '--norc', '-i')
            try:
                for _ in range(100):
                    proc = inspect(shell_pid)
                    if proc and proc.shell: break
                    time.sleep(.025)
                else: raise AssertionError('mock terminal startup')
                ref = proc.ref
                assert call('authorize_shell', shell=ref)['ok']
                shell_owner = lease(checkout(client_id(ref), shell=ref))
                work = op(shell_owner)
                for kind, filename, evidence in [('configuration_sram','demo.bit','fpga_done'), ('configuration_flash','demo.bit','programmer_readback'), ('raw_flash','asset.bin','programmer_readback')]:
                    activity(work, kind, filename, 'successful', evidence)
                assert call('finish_operation', **work)['ok']; assert call('check_in', **shell_owner)['ok']
            finally:
                os.close(shell_fd)
                try: os.kill(shell_pid, signal.SIGKILL)
                except ProcessLookupError: pass
                os.waitpid(shell_pid, 0)
            for _ in range(55): call('revoke'); call('authorize')
            allrows = []; cursor = 0
            while True:
                page = call('history_page', after=cursor); allrows.extend(page['events']); cursor = page['next_cursor']
                if not page['has_more']: break
            assert allrows[49]['outcome'] == 'attempted' and allrows[50]['outcome'] == 'successful'
            assert allrows[49]['operation_id'] == allrows[50]['operation_id']
            assert allrows[49]['activity_id'] == allrows[50]['activity_id']
            def journal():
                with sqlite3.connect(f'file:{state}/journal.sqlite3?mode=ro', uri=True) as db:
                    return db.execute('SELECT ordinal, event_id, body FROM events ORDER BY ordinal').fetchall()
            original_journal = journal()
            cached = next(e for e in allrows if e['event'] == 'checked_out')
            thread = dict(threadId='fixture-thread', displayName='Fixture agent', provider='pgc', environmentId='fixture-env')
            legacy = [dict(id=cached['event_id'], date=0, event='checkedOut', thread=thread),
                      dict(id=str(uuid4()), date=1, event='released', thread=thread)]
            legacy_path = root / 'lease-history.json'; legacy_path.write_text(json.dumps(legacy))
            photo_path = root / 'capture-history.jsonl'
            photo_path.write_text(json.dumps(dict(id=str(uuid4()), role='board', origin='pgc', thread=thread, capturedAt='2026-12-01T12:00:00Z', filename='/tmp/legacy.jpg', dimensions=dict(width=64,height=48), byteCount=123, sha256='a'*64))+'\n')
            originals = [p.read_bytes() for p in (legacy_path, photo_path)]
            reader = start([str(executable), str(root), '--live'])
            for _ in range(200):
                assert reader.poll() is None
                if (root / 'reader-ready').exists(): break
                time.sleep(.025)
            else: raise AssertionError('native reader startup')
            owner = lease(checkout('crash-agent')); work = op(owner)
            activity(work, 'raw_flash', 'interrupted.bin')
            daemon.kill(); daemon.wait(timeout=5)
            daemon = service()
            assert call('status')['operation_unresolved']
            assert reader.wait(timeout=15) == 0
            before_restart = journal()
            subprocess.run([str(executable), str(root)], check=True, timeout=10)
            assert journal() == before_restart
            assert before_restart[:len(original_journal)] == original_journal
            assert [p.read_bytes() for p in (legacy_path, photo_path)] == originals
            print('Native history live refresh, broker crash, reader restart, and legacy preservation verified')
        finally:
            for child in reversed(children):
                if child.poll() is None: child.terminate()
                child.wait(timeout=5)

if __name__ == '__main__': main()
