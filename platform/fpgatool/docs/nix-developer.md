# Interactive Linux Nix development on Intel macOS

The development loop is intentionally different from a clean named release or
qualification. From the repository root (including a fresh Git worktree):

```sh
./fpga build .#packages.x86_64-linux.examples--blink--elaborate
./fpga build .#checks.x86_64-linux.blink-elaboration
```

Edit a tracked input and repeat the command. Nix evaluates the current tracked
Git snapshot, not HEAD, including staged additions and dirty modifications.
Untracked files are excluded; use `git add` for a new source input. The command
uses system Python 3 on this path; no per-worktree virtual environment is needed.
Registered `fpga build SOURCE` and `fpga build --target ID` commands select
canonical Nix recipes. Unregistered sources use an [explicit development module](nix-development-recipes.md).
`fpga build-prod` selects clean named or registered-source releases.
For example, the clean named Nix release form is:

```sh
./fpga build-prod --target examples/blink
```

A developer output is **not** a production build manifest, qualification
record or authorization to program hardware. Qualify an existing successful
named build with the exact manifest (`fpga qualify --target ID --build-manifest
PATH`); do not rebuild merely to inspect or
qualify an already identified release. No board, flash or camera operation is
performed by developer builds. The two build workflows use the same Nix graph
and persistent store, not separate compilers.

## Incremental hardware implementation

For substantial hardware milestones, use the required [incremental mapped
qualification workflow](incremental-hardware-qualification.md): map the actual
full-capacity subsystem with the pinned stage graph and run `./fpga analyze` on
the exported route-input netlist before advancing dependent work. Review
budgets, structure and memory inference, record exact identities, and route
integrated checkpoints as planned. Developer builds remain distinct from final
implementation and physical qualification.

## Supported installables and limits

One explicit `.#packages.x86_64-linux.NAME` or `.#checks.x86_64-linux.NAME` per
invocation. Nix resolves the attribute, including component and machine
packages, rather than the CLI maintaining a second stage graph. There is no per-target peak allocation estimate or operator-held capacity lease.
For example:

```sh
./fpga build .#packages.x86_64-linux.examples--blink--map
```

`--seconds N` requests an optional guest execution deadline; ordinary builds have no default deadline. `--profile raster` selects the established raster execution profile, `--no-export` keeps the output in Linux, and `--no-link` and `-L` are accepted Nix-compatible spellings. No host Nix result symlink is created. Build output and logs are retained. Source snapshots, missing-input transfers and output copies are subject to actual available space and integrity checks, not fixed size ceilings. Missing pinned inputs, unavailable tooling, unsupported platforms and insufficient storage fail closed.

## Execution and transport

All normal builds share one automatic, nonblocking host-wide lock. They check
actual free space on the workspace, home and Podman backing filesystems before
and during execution. The reserve is 20 GB plus shutdown headroom; known large
copies are checked against their actual size before writing. No aggregate
inventory, predicted peak or reconciliation receipt is required. Explicit
storage maintenance remains serialized with builds and preserves protected
artifacts. Before admitting a writer, the guard may reclaim reproducible caches under storage pressure and remeasure available space. Reclamation preserves protected evidence and refuses unresolved writers.

The launcher uses the already provisioned rootless Podman machine, pinned
image and `fpgatool-nix` volume. The host Nix evaluator runs offline with
substituters, remote builders and import-from-derivation disabled, and a macOS
network-outbound sandbox. Pinned flake sources must already be registered.
An immutable Git source snapshot is evaluated to an exact `.drv`; the host
registered derivation input closure is compared against the guest store.
Only missing objects are transferred with native `nix-store --export` and
`--import`, using a bounded binary stream and verifying registration afterwards.
No entire realized closure is copied. An unchanged output is checked for a
complete registered closure and reused. Cold writers monitor actual guest and backing filesystem free space with shutdown headroom and execute in the existing network-disabled container. The provisioned guest project supports unlimited byte and inode quotas.

Standard SSH remote builders / `nix copy --to ssh-ng://...` would require a
separately exposed guest Nix service, authentication/trust configuration and
an independently enforced admission/cancellation boundary. A raw SSH builder
could write outside the existing named container and monitored lifecycle.
Native Nix export/import within the existing adapter avoids provisioning a
new transport or store, while retaining its integrity, free-space and termination checks.

The lock and free-space monitor are cooperative, not a hard host filesystem
quota. Guest project accounting remains available without mandatory byte or inode allocation ceilings. After an
interrupted ordinary Nix container execution, rerun the normal build command.
Under the same exclusive scratch lock, admission checks the previous ordinary
attempt, the local Podman machine and store, and the exact container identity.
A definitively exited container is removed without force; an absent container
requires an acknowledged creation or a persisted stopped-state observation.
Recovery verifies absence, synchronizes the guest and records the interruption
in the previous disposable attempt before clearing the unchanged active marker.
The next build uses the normal capacity checks and Nix cache probes, including
already completed derivations. No recovery command or additional receipt is
needed. An interruption during recovery is safe to retry.

Recovery refuses running, restarting, paused or uncertain containers, other
active containers, unavailable Podman, changed/malformed records, missing
creation acknowledgement with no container, and explicit maintenance leases.
Interrupted host evaluation, VM startup and nonordinary/protected operations
remain fail-closed because container absence does not prove their termination.
The diagnostic identifies the unresolved marker and reason; do not blindly
delete it or force-remove a container. Resolve the underlying uncertainty before
admitting new work. The VM remains running. No automatic quota resizing,
downloads, blanket GC, or second toolchain store are performed.

## Results and diagnostics

Each invocation prints an absolute developer attempt directory under
`platform/fpgatool/build/nix-developer/` and an execution directory under
`platform/fpgatool/build/nix-attempts/`. The first contains source/evaluation
transcripts, `developer.json`, and by default the selected output copied to a
host-accessible file or directory. The copy is a NAR restore of only that output,
checked against the registered NAR size and SHA-256 before and after restore.
Linux store symlinks remain symlinks and may not resolve on macOS; Linux binaries
are not macOS executables. Use the printed guest output path when the full Linux
closure is needed. `--no-export` avoids redundant host copies.

The execution directory retains the evaluated derivation, missing-input list,
transfer digest/size, warm/cold classification, build logs, registered closure
identities and verified container cleanup status. Output copies and developer
records are ordinary local diagnostics, not protected qualification evidence.
The existing conservative retention policy applies to execution receipts and
store paths; the host copies are not automatically removed by this launcher.
