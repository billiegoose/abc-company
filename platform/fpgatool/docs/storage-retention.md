# FPGA storage policy

Reproducible outputs are caches, not permanent records. A physical qualification is recorded in the target's checked-in `qualification.yaml`. It does not require retaining a bitstream, build directory, tool transcript, or Nix closure indefinitely.

Preserve at least 20 GB of physical free space on both the host and any separate Podman backing volume. Serialize disk-intensive operations through the shared build guard or maintenance lease. Monitor actual free space throughout builds, with additional shutdown headroom. Reclaim reproducible caches when space is insufficient before admitting another writer. Do not reclaim while an unresolved writer exists. Ordinary builds do not require predicted peak reservations, fixed allocation quotas or default execution deadlines.

Nix store reclamation respects native liveness and selects reproducible generated stages. Preserve provisioned offline inputs, private toolchain inputs, original flash recovery data, and irreplaceable research checkpoints. Unknown or uncommitted inputs must not be assumed reproducible.

Use `./fpga storage --help` for maintenance commands. Generated output can be rebuilt from its original commit and pinned inputs; Git preserves qualification history. No qualification archive or historical retirement approval is required.
