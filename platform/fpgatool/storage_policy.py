"""Host-wide FPGA capacity checks; callers own measurement and admission.

No filesystem scanning, cleanup, or process management is implicit here.
Use fresh, conservative byte totals under the shared capacity lease. This is
an integration contract, not a replacement for the operating procedure.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import fcntl
import hashlib
import json
from pathlib import Path
import re
import shutil

CONFIG = Path(__file__).with_name("storage-policy.json")
_scratch = ContextVar('capacity_scratch', default=None)


def load_policy():
    policy = json.loads(CONFIG.read_text(encoding="utf-8"))
    reserve = policy["minimum_host_free_bytes"]
    if (type(reserve) is not int or reserve < 20_000_000_000
            or policy["retained_artifact_and_cache_budget_bytes"] is not None
            or policy["budget_basis"]["aggregate_retention_cap_enabled"] is not False
            or policy["max_concurrent_disk_intensive_operations"] != 1):
        raise ValueError("invalid configured storage policy")
    return policy


@dataclass(frozen=True)
class Capacity:
    protected_bytes: int
    retained_and_cache_bytes: int
    host_available_bytes: int
    peak_additional_bytes: int
    additional_retained_bytes: int
    accounting_complete: bool
    lease_owned: bool
    other_disk_intensive_operation: bool = False


def admission_failure(capacity: Capacity) -> str | None:
    """Return the first failure reason, or None for a bounded admission.

    Peak is additional allocation above the current measured usage (including
    concurrent unavoidable growth and safety margin); retained growth is the
    additional durable portion. Current retained includes protected evidence,
    ordinary retained attempts, caches and conservatively charged unknowns.
    Never subtract an expected eviction or an unverified reclamation.
    """
    policy = load_policy()
    reserve = policy["minimum_host_free_bytes"]
    numbers = (capacity.protected_bytes, capacity.retained_and_cache_bytes,
               capacity.host_available_bytes, capacity.peak_additional_bytes,
               capacity.additional_retained_bytes)
    if any(type(value) is not int or value < 0 for value in numbers):
        return "invalid byte accounting"
    if (capacity.protected_bytes > capacity.retained_and_cache_bytes or
            capacity.additional_retained_bytes > capacity.peak_additional_bytes):
        return "inconsistent byte accounting"
    if not capacity.lease_owned or capacity.other_disk_intensive_operation:
        return "shared capacity lease unavailable or another operation active"
    if not capacity.accounting_complete:
        return "incomplete host storage accounting; admission denied"
    if capacity.host_available_bytes - capacity.peak_additional_bytes < reserve:
        return "host free-space reserve would be breached"
    return None


def capacity_lease_path():
    return Path.home()/'.yardmaster/resources/abc-company/build-capacity.lock'


def nix_execution_marker():
    return capacity_lease_path().with_suffix('.nix-active.json')


def require_no_unresolved_nix():
    marker = nix_execution_marker()
    if marker.exists() or marker.is_symlink():
        raise ValueError(f'unresolved Nix execution; verify termination before recovery: {marker}')


def read_capacity_owner(expected_sha256=None):
    """Read the cooperative lease snapshot and optionally check its identity."""
    if expected_sha256 is not None and (
            not isinstance(expected_sha256, str) or not re.fullmatch(r'[0-9a-f]{64}', expected_sha256)):
        raise ValueError('supply the SHA-256 of the operator-held, capacity-admitted owner.txt')
    root = capacity_lease_path()
    owner = root/'owner.txt'
    if not root.is_dir() or root.is_symlink() or not owner.is_file() or owner.is_symlink():
        raise ValueError('shared build-capacity lease missing or changed')
    content = owner.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    if expected_sha256 is not None and digest != expected_sha256:
        raise ValueError('shared build-capacity lease missing or changed')
    return content, digest


@dataclass(frozen=True)
class BuildReservation:
    owner_sha256: str
    host_available_bytes: int
    peak_bytes: int
    minimum_free_bytes: int

    @contextmanager
    def lock_scratch(self):
        """Hold the shared scratch lock and hand its descriptor to writers."""
        require_no_unresolved_nix()
        read_capacity_owner(self.owner_sha256)
        held = _scratch.get()
        if held is not None:
            owner, descriptor = held
            if owner != self.owner_sha256:
                raise ValueError('nested scratch uses a different capacity owner')
            yield descriptor
            return
        # Keep a stable inode beside the lease so releasing or recreating the
        # lease directory cannot give a second compressor a different lock.
        path = capacity_lease_path().with_suffix('.scratch.lock')
        with path.open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError('another build is using the shared compression scratch') from exc
            require_no_unresolved_nix()
            read_capacity_owner(self.owner_sha256)
            token = _scratch.set((self.owner_sha256, lock.fileno()))
            try:
                yield lock.fileno()
            finally:
                _scratch.reset(token)

    def check_scratch(self, directory, required):
        content, _ = read_capacity_owner(self.owner_sha256)
        home = Path.home()
        available = shutil.disk_usage(home).free
        growth = max(0, self.host_available_bytes - available)
        if directory.stat().st_dev != home.stat().st_dev:
            record = json.loads(content)
            baseline = record.get('external_available_bytes')
            if (record.get('accounting_complete') is not True or
                    record.get('podman_includes_guest_nix') is not True or
                    record.get('podman_backing_path') != str(directory) or
                    type(baseline) is not int or baseline < 0):
                raise ValueError('no admitted scratch budget for the build volume')
            external = shutil.disk_usage(directory).free
            growth += max(0, baseline - external)
            available = min(available, external)
        if growth + required > self.peak_bytes or available - required < self.minimum_free_bytes:
            raise ValueError(f'needs {required} bytes of reserved scratch space')


def build_reservation(workspace, expected_sha256=None):
    """Capture the admitted worktree's peak allocation before starting a build."""
    require_no_unresolved_nix()
    content, digest = read_capacity_owner(expected_sha256)
    record = json.loads(content)
    if (not isinstance(record, dict) or record.get('decision') != 'admitted'
            or record.get('workspace') != str(workspace.resolve())):
        raise ValueError('no admitted build-capacity lease for this worktree')
    available, peak = record.get('host_available_bytes'), record.get('peak_bytes')
    floor = load_policy()['minimum_host_free_bytes']
    if any(type(value) is not int or value < 0 for value in (available, peak)) or available - peak < floor:
        raise ValueError('invalid peak budget in the admitted build-capacity lease')
    return BuildReservation(digest, available, peak, floor)
