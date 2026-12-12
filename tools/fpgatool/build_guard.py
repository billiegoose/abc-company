"""Serialize builds and monitor free space, without an operator capacity lease."""
from contextlib import contextmanager
from contextvars import ContextVar
import fcntl
from pathlib import Path
import shutil
import uuid

from storage_policy import capacity_lease_path, load_policy, require_no_unresolved_nix

# Stop early enough to leave room for log writes, writeback and termination.
STOP_MARGIN = 2 * 1024**3
_active = ContextVar('active_build_guard', default=None)


class BuildGuard:
    def __init__(self, workspace, lock):
        self.workspace = Path(workspace).resolve()
        self.lock = lock
        self.owner_sha256 = uuid.uuid4().hex + uuid.uuid4().hex
        self.minimum_free_bytes = load_policy()['minimum_host_free_bytes']
        self.paths = {Path.home(), self.workspace}
        self.scratch_devices = {}

    def check(self, required=0):
        if type(required) is not int or required < 0:
            raise ValueError('invalid free-space requirement')
        samples = [shutil.disk_usage(path).free for path in self.paths]
        for original, device in self.scratch_devices.items():
            path = original
            while not path.exists():
                path = path.parent
            if path.stat().st_dev != device:
                raise ValueError('scratch volume identity changed during build')
            samples.append(shutil.disk_usage(path).free)
        free = min(samples)
        if free - max(required, STOP_MARGIN) < self.minimum_free_bytes:
            raise ValueError('disk space below build safety threshold; preserve 20 GB free plus shutdown headroom')
        return {'host_available_bytes': shutil.disk_usage(Path.home()).free,
                'minimum_available_bytes': free}

    def check_scratch(self, directory, required):
        path = Path(directory).resolve()
        while not path.exists():
            path = path.parent
        device = path.stat().st_dev
        if path in self.scratch_devices and self.scratch_devices[path] != device:
            raise ValueError('scratch volume identity changed during build')
        self.scratch_devices[path] = device
        return self.check(required)

    @contextmanager
    def lock_scratch(self):
        if _active.get() is not self:
            raise ValueError('build guard is not active')
        require_no_unresolved_nix()
        self.check()
        yield self.lock.fileno()


def current_guard():
    return _active.get()


@contextmanager
def build_guard(workspace):
    workspace = Path(workspace).resolve()
    existing = current_guard()
    if existing is not None:
        if existing.workspace != workspace:
            raise ValueError('nested build uses a different workspace')
        yield existing
        return
    lease = capacity_lease_path()
    lease.parent.mkdir(parents=True, exist_ok=True)
    # Use the same stable inode as historical maintenance and build commands.
    with lease.with_suffix('.scratch.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError('another FPGA build or storage operation is active') from exc
        if lease.exists() or lease.is_symlink():
            raise ValueError('an existing explicit storage maintenance lease is active')
        guard = BuildGuard(workspace, lock)
        guard.check()
        marker = lease.with_suffix('.nix-active.json')
        if marker.exists() or marker.is_symlink():
            from nix_recovery import recover
            recover(workspace, guard, marker, lease)
        require_no_unresolved_nix()
        guard.check()
        token = _active.set(guard)
        try:
            yield guard
        finally:
            _active.reset(token)
