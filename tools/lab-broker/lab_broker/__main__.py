"""Run with python3 -m lab_broker; POSIX only, no third-party imports."""
import argparse
import json
import os
from pathlib import Path
import signal
import socket
import sqlite3
import stat
import subprocess
import sys
import time

from .broker import ADMIN, Broker
from .storage import Store, private
from .production import app_directory, compatibility_gate, compatibility_lock, legacy_exclusion, state_directory, install_fence, remove_fence


def boot_identity():
    if sys.platform.startswith('linux'):
        return Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    if sys.platform == 'darwin':
        return subprocess.check_output(['/usr/sbin/sysctl', '-n', 'kern.boottime'],
                                       timeout=2, text=True).strip()
    return 'unknown'


def read_frame(wire, limit):
    deadline = time.monotonic() + 2
    data = bytearray()
    while b'\n' not in data:
        wire.settimeout(max(0.001, deadline - time.monotonic()))
        chunk = wire.recv(min(4096, limit + 1 - len(data)))
        if not chunk or len(data) + len(chunk) > limit or time.monotonic() >= deadline:
            raise ValueError('invalid frame')
        data.extend(chunk)
    line, _, extra = data.partition(b'\n')
    if extra:
        raise ValueError('one request per connection')
    return json.loads(line)


def serve(root, *, production=False):
    if production:
        # Hold the old authority interlock until the new listener has closed.
        with legacy_exclusion(app_directory()):
            return serve_namespace(root, production=True)
    return serve_namespace(root)


def serve_namespace(root, *, production=False):
    os.umask(0o077)
    store = Store(root)
    wire = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    path = store.root / 'broker.sock'
    bound = False
    stopped = False

    def stop(signum, frame):
        nonlocal stopped
        stopped = True

    previous = {sig: signal.signal(sig, stop) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        if production:
            # No transition over a live compatibility reservation. A stopped
            # service with unresolved work must be reconciled before restart.
            with compatibility_gate(compatibility_lock()):
                broker = Broker(store, boot=boot_identity())
        else:
            broker = Broker(store, boot=boot_identity())
        if path.exists() or path.is_symlink():
            private(path, 0o600, stat.S_ISSOCK)
            path.unlink()  # Only the namespace lock holder can remove a stale socket.
        wire.bind(str(path))
        bound = True
        os.chmod(path, 0o600)
        wire.listen(16)
        wire.settimeout(0.25)
        while not stopped:
            broker.handle(dict(version=1, command='status'))
            try:
                connection, _ = wire.accept()
            except socket.timeout:
                continue
            with connection:
                try:
                    request = read_frame(connection, 8192)
                except (ValueError, OSError, RecursionError):
                    response = dict(version=1, ok=False, code='invalid_request')
                else:
                    # Storage failures escape and terminate the authority. No
                    # success response or further admission follows uncertainty.
                    response = broker.handle(request)
                try:
                    connection.settimeout(2)
                    connection.sendall(json.dumps(response, ensure_ascii=True).encode() + b'\n')
                except OSError:
                    pass  # Committed state enables safe lost-reply retries.
    finally:
        wire.close()
        if bound:
            path.unlink(missing_ok=True)
        store.close()
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def request(root, command, **fields):
    root = Path(root).absolute()
    private(root, 0o700, stat.S_ISDIR)
    path = root / 'broker.sock'
    private(path, 0o600, stat.S_ISSOCK)
    payload = dict(version=1, command=command, **fields)
    if command in ADMIN:
        fd = os.open(root / 'admin.key', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'r') as stream:
            private(stream.fileno(), 0o600, stat.S_ISREG)
            payload['admin_token'] = stream.read(65)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as wire:
        wire.settimeout(2)
        wire.connect(str(path))
        wire.sendall(json.dumps(payload).encode() + b'\n')
        return read_frame(wire, 262144)


def main():
    parser = argparse.ArgumentParser(description='Headless lab lease authority (no hardware drivers)')
    parser.add_argument('--state-dir', type=Path,
                        default=None)
    parser.add_argument('--production', action='store_true', help='use the canonical physical-lab namespace and legacy exclusion')
    parser.add_argument('command', choices=['serve', 'status', 'history', 'authorize', 'revoke', 'cutover', 'rollback'])
    args = parser.parse_args()
    if args.production and args.state_dir is not None:
        parser.error('--production cannot be combined with --state-dir')
    root = state_directory() if args.production else (args.state_dir or Path.home() / '.local/state/anana-lab-broker-staging')
    if not args.production and root.resolve() == state_directory().resolve():
        parser.error('the canonical namespace requires --production')
    try:
        if args.command == 'serve':
            serve(root, production=args.production)
            return 0
        if args.command == 'cutover':
            if not args.production:
                parser.error('cutover requires --production')
            install_fence(app_directory(), compatibility_lock())
            print('Legacy authority fenced. Start the headless service and authorize separately.')
            return 0
        if args.command == 'rollback':
            if not args.production:
                parser.error('rollback requires --production')
            with legacy_exclusion(app_directory(), exclusive=True), compatibility_gate(compatibility_lock()):
                store = Store(root)
                try:
                    old = store.load()
                    if old and (old['authorized'] or old['owner'] or old['waiters'] or old['operation']):
                        raise ValueError('revoke and drain headless authority before rollback')
                    remove_fence(app_directory())
                finally:
                    store.close()
            print('Stopped and drained; legacy fence removed. Keep the headless service disabled.')
            return 0
        response = request(root, args.command)
        print(json.dumps(response, indent=2))
        return 0 if response['ok'] else 1
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
        # Never include request bodies, credentials, or raw database contents.
        print('lab-broker: cannot access private authority (' + type(error).__name__ + '). Check service, legacy authority, compatibility reservation and recovery state.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
