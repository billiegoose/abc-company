#!/usr/bin/env python3
"""Run inside a native Codex T3 thread. Isolated broker, mock hardware/JPEGs only."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

APP = Path(__file__).resolve().parents[1]
HOST = APP.parents[1] / 'platform/fpgatool'
BROKER = APP.parents[1] / 'platform/lab_broker'
sys.path[:0] = [str(HOST), str(BROKER)]
from agent_client import resolve
from lab_broker.__main__ import request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--images', type=Path, required=True, help='new directory for mock JPEGs to view after the test')
    args = parser.parse_args()
    assert 'PGC_SESSION_ID' not in os.environ, 'run this fixture in native Codex, not PGC'
    identity = resolve()
    assert identity and identity.provider == 'codex'
    print('Native T3 thread:', identity.thread_id, 'environment:', identity.environment_id, flush=True)
    args.images.mkdir(mode=0o700)
    subprocess.run(['swift', 'build', '--jobs', '2'], cwd=APP, check=True)
    binary = Path(subprocess.check_output(['swift', 'build', '--show-bin-path'], cwd=APP, text=True).strip())
    with tempfile.TemporaryDirectory(prefix='lab97-', dir='/tmp') as temporary:
        root = Path(temporary)
        state = root / 'state'
        executable = root / 'smoke'
        subprocess.run(['swiftc', '-parse-as-library', '-I', str(binary / 'Modules'),
                        str(APP / 'tests-support/HeadlessBrokerSmoke.swift'),
                        *map(str, sorted((binary / 'ApplePieCore.build').glob('*.swift.o'))),
                        '-o', str(executable)], check=True)
        (root / 'operation-unresolved').mkdir(mode=0o700)
        service = subprocess.Popen([sys.executable, '-m', 'lab_broker', '--state-dir', str(state), 'serve'], cwd=BROKER)
        swift = None
        try:
            for _ in range(200):
                try:
                    request(state, 'status')
                    break
                except (OSError, ValueError):
                    time.sleep(.025)
            else:
                raise RuntimeError('temporary broker did not start')
            # Separate command processes, using only isolated paths; never change HOME or live sockets.
            prelude = '''import sys
from pathlib import Path
import applepie
import fpgatool
root = Path(sys.argv.pop(1))
applepie.app_directory = lambda: root
applepie.broker_directory = lambda: root / 'state'
'''
            def cli(*argv, ok=True):
                result = subprocess.run([sys.executable, '-B', '-c', prelude + '\nraise SystemExit(fpgatool.main())', str(root), *argv],
                                        cwd=HOST, text=True, capture_output=True, timeout=30)
                assert (result.returncode == 0) == ok, result.stderr
                return result.stdout.strip() if ok else result.stderr.strip()
            assert 'unauthorized' in cli('lease', 'checkout', ok=False)
            swift = subprocess.Popen([str(executable), str(root), '--native'], stdout=subprocess.PIPE, text=True)
            for _ in range(200):
                if swift.poll() is not None:
                    raise RuntimeError('native mock endpoint exited')
                if (root / 'capture.sock').exists() and request(state, 'status')['authorized']:
                    break
                time.sleep(.025)
            else:
                raise RuntimeError('native mock endpoint did not start')
            assert 'Checked out' in cli('lease', 'checkout')
            assert 'checked_out: True' in cli('lease', 'status')
            subprocess.run([sys.executable, '-B', '-c', prelude + '''
with applepie.operation(30, root=root / 'reservation'):
    assert applepie.remaining(required=True) > 0
    print('Mock FPGA operation admitted and drained')
''', str(root)], cwd=HOST, check=True, timeout=30)
            for camera in ('board', 'monitor'):
                path = Path(cli('capture', camera))
                assert path.is_file()
                image = args.images / (camera + '.jpg')
                shutil.copyfile(path, image)
                image.chmod(0o600)
                print('Mock JPEG:', image.resolve(), flush=True)
            assert 'Check-in requested' in cli('lease', 'check-in')
            assert 'checked_out: False' in cli('lease', 'status')
            (root / 'done').touch()
            output = swift.communicate(timeout=10)[0]
            assert swift.returncode == 0 and 'SWIFT VERIFIED' in output, output
            events = request(state, 'history')['events']
            checked = [e for e in events if e['event'] == 'checked_out']
            assert len(checked) == 1
            assert checked[0]['client']['client_id'] == identity.client_id
            assert checked[0]['client']['t3']['thread_id'] == identity.thread_id
            assert checked[0]['client']['t3']['provider'] == 'codex'
            assert checked[0]['client']['t3']['environment_id'] == identity.environment_id
            assert not any(word in json.dumps(events) for word in ('lease_token', 'checkout_id', 'operation_token', 'ticket"'))
            print('NATIVE CODEX FIXTURE VERIFIED', flush=True)
        finally:
            if swift and swift.poll() is None:
                swift.terminate()
                swift.wait(timeout=5)
            service.terminate()
            service.wait(timeout=5)


if __name__ == '__main__':
    main()
