"""Production namespace and backwards-compatible authority exclusion.

The legacy Swift server takes an exclusive flock on capture.lock. The new
service and camera-only GUI hold shared locks on that same permanent inode.
Never remove or replace it, even for rollback.
"""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import stat
import sys

from .storage import directory_sync, file_fd, private


def state_directory():
    return Path.home() / '.local/state/anana-lab-broker'


def app_directory():
    return Path.home() / ('Library/Application Support/APPLEPIE' if sys.platform == 'darwin'
                          else '.local/state/anana-applepie')


def compatibility_lock():
    return Path.home() / '.yardmaster/resources/abc-company/basys3.lock'


@contextmanager
def legacy_exclusion(app, *, exclusive=False, cutover=False):
    app.mkdir(mode=0o700, parents=True, exist_ok=True)
    private(app, 0o700, stat.S_ISDIR)
    fd = file_fd(app / 'capture.lock')
    try:
        fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        marker = app / 'operation-unresolved'
        if cutover:
            # A directory is deliberately incompatible with legacy operation
            # markers: the old coordinator treats nonregular markers as blocked
            # indefinitely and cannot create or unlink an operation file here.
            if os.path.lexists(marker):
                raise ValueError('legacy interlock exists; reconcile before cutover')
        else:
            private(marker, 0o700, stat.S_ISDIR)
            if any(marker.iterdir()):
                raise ValueError('invalid production fence')
        yield
    finally:
        os.close(fd)


@contextmanager
def compatibility_gate(lock):
    """Take the existing mkdir reservation briefly during authority transition."""
    lock.parent.mkdir(parents=True, exist_ok=True)
    fd = file_fd(lock.parent / 'basys3.lock.guard')
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        lock.mkdir(mode=0o700)  # Even an empty or stale-looking reservation blocks migration.
        try:
            yield
        finally:
            lock.rmdir()
    finally:
        os.close(fd)


def install_fence(app, lock):
    with legacy_exclusion(app, exclusive=True, cutover=True), compatibility_gate(lock):
        marker = app / 'operation-unresolved'
        marker.mkdir(mode=0o700)
        directory_sync(app)


def remove_fence(app):
    # Caller holds the exclusive legacy lock, compatibility gate and verified
    # stopped, drained namespace lock. Never remove a regular legacy marker.
    marker = app / 'operation-unresolved'
    private(marker, 0o700, stat.S_ISDIR)
    marker.rmdir()
    directory_sync(app)
