"""Serialize builds and monitor free space, without an operator capacity lease."""
from contextlib import contextmanager
from contextvars import ContextVar
import fcntl
import json
import os
import stat
from pathlib import Path
import shutil
import uuid

from storage_policy import capacity_lease_path, load_policy, require_no_unresolved_nix, read_capacity_owner

# Stop early enough to leave room for log writes, writeback and termination.
STOP_MARGIN = 2 * 1024**3
INHERITED_GUARD = 'FPGATOOL_INHERITED_BUILD_GUARD'
_active = ContextVar('active_build_guard', default=None)


class BuildGuard:
    def __init__(self, workspace, lock, owner=None):
        self.workspace = Path(workspace).resolve()
        self.lock = lock
        self.explicit_owner = owner
        self.owner_sha256 = owner or (uuid.uuid4().hex + uuid.uuid4().hex)
        self.minimum_free_bytes = load_policy()['minimum_host_free_bytes']
        self.paths = {Path.home(), self.workspace}
        if Path("/nix/store").exists():
            self.paths.add(Path("/nix/store"))
        self.scratch_devices = {}

    def ensure_space(self):
        """Reclaim only between writers, never while a build is active."""
        try:
            return self.check()
        except ValueError as exc:
            if not str(exc).startswith('disk space below build safety threshold'):
                raise
        from storage_reclaim import reclaim_attempts, clean_retired, native_store_reclaim, guest_maintenance
        from subprocess import SubprocessError
        errors = []
        for action in (lambda: reclaim_attempts(self.workspace, self.owner_sha256, pressure=True),
                       lambda: clean_retired(self.workspace, self.owner_sha256, pressure=True),
                       lambda: native_store_reclaim(self.workspace, self.owner_sha256, pressure=True),
                       lambda: guest_maintenance(self.workspace, self.owner_sha256)):
            require_no_unresolved_nix()
            try:
                action()
            except (ValueError, OSError, SubprocessError) as exc:
                errors.append(str(exc))
            require_no_unresolved_nix()
            try:
                return self.check()
            except ValueError as exc:
                if not str(exc).startswith('disk space below build safety threshold'):
                    raise
        raise ValueError('disk space below build safety threshold after safe reclamation: ' + '; '.join(errors))

    def check(self, required=0):
        if type(required) is not int or required < 0:
            raise ValueError('invalid free-space requirement')
        if self.explicit_owner is not None:
            read_capacity_owner(self.explicit_owner)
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
def inherited_guard(workspace, owner, lease, payload):
    data = json.loads(payload)
    if set(data) != {'fd', 'workspace', 'owner', 'explicit'} or data['workspace'] != str(workspace) or (owner is not None and owner != data['owner']):
        raise ValueError('inherited build guard identity differs')
    fd = data['fd']
    if type(fd) is not int or fd < 3 or not isinstance(data['owner'], str) or len(data['owner']) != 64 or data['explicit'] not in (None, data['owner']):
        raise ValueError('invalid inherited build guard')
    actual = os.fstat(fd)
    expected = lease.with_suffix('.scratch.lock').stat()
    if not stat.S_ISREG(actual.st_mode) or (actual.st_dev, actual.st_ino) != (expected.st_dev, expected.st_ino):
        raise ValueError('inherited descriptor does not identify the shared scratch lock')
    # A separate open must be excluded; the inherited open description must
    # retain the exclusive flock. Never unlock it from the child.
    with lease.with_suffix('.scratch.lock').open('a') as probe:
        try:
            fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            raise ValueError('inherited build guard is not locked')
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if data['explicit'] is not None:
        raw, _ = read_capacity_owner(data['explicit'])
        if json.loads(raw).get('workspace') != str(workspace):
            raise ValueError('inherited explicit lease workspace differs')
    elif lease.exists() or lease.is_symlink():
        raise ValueError('unexpected explicit lease during inherited build')
    with os.fdopen(os.dup(fd), 'a') as lock:
        guard = BuildGuard(workspace, lock, data['explicit'])
        guard.owner_sha256 = data['owner']
        require_no_unresolved_nix()
        token = _active.set(guard)
        try:
            guard.check()
            yield guard
        finally:
            _active.reset(token)


@contextmanager
def build_guard(workspace, owner=None):
    workspace = Path(workspace).resolve()
    existing = current_guard()
    if existing is not None:
        if existing.workspace != workspace or (owner is not None and owner != existing.owner_sha256):
            raise ValueError('nested build uses a different workspace')
        yield existing
        return
    lease = capacity_lease_path()
    if INHERITED_GUARD in os.environ:
        with inherited_guard(workspace, owner, lease, os.environ[INHERITED_GUARD]) as guard:
            yield guard
        return
    lease.parent.mkdir(parents=True, exist_ok=True)
    # Use the same stable inode as historical maintenance and build commands.
    with lease.with_suffix('.scratch.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError('another FPGA build or storage operation is active') from exc
        if owner is None:
            if lease.exists() or lease.is_symlink():
                raise ValueError('an existing explicit storage maintenance lease is active')
        else:
            raw, _ = read_capacity_owner(owner)
            record = json.loads(raw)
            if record.get('workspace') != str(workspace) or record.get('decision') not in ('maintenance-only', 'admitted'):
                raise ValueError('explicit storage lease belongs to another operation')
        guard = BuildGuard(workspace, lock, owner)
        marker = lease.with_suffix('.nix-active.json')
        if marker.exists() or marker.is_symlink():
            if owner is not None:
                require_no_unresolved_nix()
            from nix_recovery import recover
            recover(workspace, guard, marker, lease)
        require_no_unresolved_nix()
        token = _active.set(guard)
        try:
            guard.ensure_space()
            yield guard
        finally:
            _active.reset(token)
