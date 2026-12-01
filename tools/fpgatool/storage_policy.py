"""Pure host-wide FPGA capacity decision; callers own measurement and lease.

No filesystem scanning, cleanup, or process management is implicit here.
Use fresh, conservative byte totals under the shared capacity lease. This is
an integration contract, not a replacement for the operating procedure.
"""

from dataclasses import dataclass
import json
from pathlib import Path

CONFIG = Path(__file__).with_name("storage-policy.json")


def load_policy():
    policy = json.loads(CONFIG.read_text(encoding="utf-8"))
    basis = policy["budget_basis"]
    values = (basis["baseline_bytes"], basis["additional_allowance_bytes"],
              policy["retained_artifact_and_cache_budget_bytes"],
              policy["minimum_host_free_bytes"])
    if any(type(value) is not int or value < 0 for value in values):
        raise ValueError("invalid configured storage budget")
    if values[0] + values[1] != values[2]:
        raise ValueError("configured cap does not match fixed baseline plus allowance")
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
    budget = policy["retained_artifact_and_cache_budget_bytes"]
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
    if capacity.protected_bytes > budget:
        return "protected evidence exceeds retained/cache budget; operator decision required"
    if not capacity.accounting_complete:
        return "incomplete host storage accounting; admission denied"
    if capacity.retained_and_cache_bytes + capacity.additional_retained_bytes > budget:
        return "retained/cache budget exceeded; no automatic evidence deletion"
    if capacity.host_available_bytes - capacity.peak_additional_bytes < reserve:
        return "host free-space reserve would be breached"
    return None
