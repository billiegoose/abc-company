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


def serve(root):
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


def request(root, command):
    root = Path(root).absolute()
    private(root, 0o700, stat.S_ISDIR)
    path = root / 'broker.sock'
    private(path, 0o600, stat.S_ISSOCK)
    payload = dict(version=1, command=command)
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
    parser = argparse.ArgumentParser(description='Isolated headless lab lease authority (no hardware access)')
    parser.add_argument('--state-dir', type=Path,
                        default=Path.home() / '.local/state/anana-lab-broker-staging')
    parser.add_argument('command', choices=['serve', 'status', 'history', 'authorize', 'revoke'])
    args = parser.parse_args()
    try:
        if args.command == 'serve':
            serve(args.state_dir)
            return 0
        response = request(args.state_dir, args.command)
        print(json.dumps(response, indent=2))
        return 0 if response['ok'] else 1
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
        # Never include request bodies, credentials, or raw database contents.
        print('lab-broker: cannot access private authority (' + type(error).__name__ + ')', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
