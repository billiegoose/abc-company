#!/usr/bin/env python3
"""Mock native camera integration, without Swift Testing or physical devices.

Optionally supply --pgc-checkout with a managed checkout of PGC protocol v3.
No shared checkout, live lab state or Camera permission is changed.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

APP = Path(__file__).resolve().parents[1]
BROKER = APP.parents[1] / 'platform/lab_broker'
HOST = APP.parents[1] / 'platform/fpgatool'
sys.path.insert(0, str(BROKER))
from lab_broker.__main__ import request


def send(path, fields):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as wire:
        wire.settimeout(5)
        wire.connect(str(path))
        wire.sendall(json.dumps(fields).encode() + b'\n')
        with wire.makefile('rb') as stream:
            return json.loads(stream.readline())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pgc-checkout', type=Path)
    args = parser.parse_args()
    if args.pgc_checkout:
        sys.path.insert(0, str(args.pgc_checkout.resolve()))
        import camera_bridge
        assert camera_bridge.PROTOCOL_VERSION == 3
    subprocess.run(['swift', 'build', '--jobs', '2'], cwd=APP, check=True)
    binary = Path(subprocess.check_output(['swift', 'build', '--show-bin-path'], cwd=APP, text=True).strip())
    with tempfile.TemporaryDirectory(prefix='lab92-', dir='/tmp') as temporary:
        root = Path(temporary)
        executable = root / 'smoke'
        subprocess.run(['swiftc', '-parse-as-library', '-I', str(binary / 'Modules'),
                        str(APP / 'tests-support/HeadlessBrokerSmoke.swift'),
                        *map(str, sorted((binary / 'ApplePieCore.build').glob('*.swift.o'))),
                        '-o', str(executable)], check=True)
        state = root / 'state'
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
            swift = subprocess.Popen([str(executable), str(root)], stdout=subprocess.PIPE, text=True)
            # Wait for the native endpoint and authorization without blocking indefinitely on stdout.
            for _ in range(200):
                if swift.poll() is not None:
                    raise RuntimeError('native mock endpoint exited')
                if (root / 'capture.sock').exists() and request(state, 'status')['authorized']:
                    break
                time.sleep(.025)
            else:
                raise RuntimeError('native mock endpoint did not start')
            # Use the maintained client itself to create the PGC credential file.
            sys.path.insert(0, str(HOST))
            import applepie
            from argparse import Namespace
            from unittest.mock import patch
            with patch.object(applepie, 'app_directory', return_value=root), patch.object(applepie, 'broker_directory', return_value=state), patch.dict(os.environ, {'PGC_SESSION_ID': 'test-client'}, clear=True):
                applepie.lease_command(Namespace(action='checkout', thread_id='test-thread', display_name='Test'))
            credential = root / 'fpga-sessions' / (hashlib.sha256(b'test-client').hexdigest() + '.json')
            lease = json.loads(credential.read_text())['lease_token']
            fields = dict(version=3, command='capture', session='test-client', camera='board', lease_token=lease)
            assert send(root / 'capture.sock', dict(fields, session='wrong-client'))['code'] == 'stale_lease'
            if args.pgc_checkout:
                result = camera_bridge.request_capture('board', session_id='test-client', socket_path=root / 'capture.sock')
                assert result.metadata['code'] == 'camera_not_allowed' and result.jpeg_data is None
                print('PGC v3 credential lookup and native adapter denial verified')
            else:
                assert send(root / 'capture.sock', fields)['code'] == 'camera_not_allowed'
            (root / 'done').touch()
            output = swift.communicate(timeout=10)[0]
            assert swift.returncode == 0 and 'SWIFT VERIFIED' in output, output
            assert request(state, 'status')['owner']['client_id'] == 'test-client'
            assert not (root / 'capture.sock').exists()
            print('Native adapter and headless lease persistence verified')
        finally:
            if swift and swift.poll() is None:
                swift.terminate()
                swift.wait(timeout=5)
            service.terminate()
            service.wait(timeout=5)


if __name__ == '__main__':
    main()
