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
The existing `fpga build SOURCE` and `fpga build --target ID` syntax continues
to dispatch to the original build implementation. `fpga build-prod` explicitly
selects that implementation, with its existing arguments, defaults and checks.
For example, the clean named Nix release form is:

```sh
./fpga build-prod --target blink --engine nix \
  --capacity-owner-sha256 "$OWNER" --peak-bytes "$PEAK"
```

A developer output is **not** a production build manifest, qualification
record or authorization to program hardware. Qualify an existing successful
named build with the exact manifest (`fpga qualify --target ID --build-manifest
PATH` plus its usual capacity argument); do not rebuild merely to inspect or
qualify an already identified release. No board, flash or camera operation is
performed by developer builds. The two build workflows use the same Nix graph
and persistent store, not separate compilers.

## Supported installables and limits

One explicit `.#packages.x86_64-linux.NAME` or `.#checks.x86_64-linux.NAME` per
invocation. Nix resolves the attribute, including component and machine
packages, rather than the CLI maintaining a second stage graph. The two Blink
elaboration variants and Blink elaboration check have a 12,000,000,000-byte
reservation default. Other attributes and the raster execution profile require
an explicit `--peak-bytes BYTES`; this is a total additional allocation bound,
not an estimate of a stage's output size. For example:

```sh
./fpga build .#packages.x86_64-linux.examples--blink--map \
  --peak-bytes 12000000000
```

The example is an admission request, not a guarantee that the current machine
can safely realize it. `--seconds N` sets the guest execution deadline (2–3600,
default 900), `--profile raster` selects the established larger-memory profile,
`--no-export` keeps the output in Linux, and `--no-link` and `-L` are accepted
Nix-compatible spellings. No host Nix result symlink is created; build output
and logs are retained, and build transcripts are printed on success. Source
snapshots, missing-input transfer and individual host output copies are bounded
at 256 MiB each, with additional entry-count and metadata limits. Larger output
copies require `--no-export`; larger source/transfer needs require a separately
reviewed workflow. Missing pinned local inputs, unavailable tooling, unsupported
platforms, exhausted quota or insufficient storage fail without provisioning.

## Execution and transport

The launcher acquires the same atomic host-wide lease as production. It records
actual APFS allocation-pool measurements covering registered worktrees, host
Nix store, shared evidence/vendor installation, caches and Podman backing;
unknown allocations are conservatively held. Shared APFS volumes and guest
Nix are not counted twice. This whole-pool accounting deliberately includes
unrelated used space; it is an upper bound, not a precise FPGA-only breakdown.
The current policy has no fixed aggregate cap. Both internal and external
backing free-space reserves are checked, and normal authorized project preflight
runs under the lease. Existing unknown/protected records remain held.

The launcher uses the already provisioned rootless Podman machine, pinned
image and `fpgatool-nix` volume. The host Nix evaluator runs offline with
substituters, remote builders and import-from-derivation disabled, and a macOS
network-outbound sandbox. Pinned flake sources must already be registered.
An immutable Git source snapshot is evaluated to an exact `.drv`; the host
registered derivation input closure is compared against the guest store.
Only missing objects are transferred with native `nix-store --export` and
`--import`, using a bounded binary stream and verifying registration afterwards.
No entire realized closure is copied. An unchanged output is checked for a
complete registered closure and reused. Cold writers require the existing
verified hard project quota, reserve its remaining headroom and shutdown
margin, and execute in the existing network-disabled bounded container.

Standard SSH remote builders / `nix copy --to ssh-ng://...` would require a
separately exposed guest Nix service, authentication/trust configuration and
an independently enforced admission/cancellation boundary. A raw SSH builder
could write outside the existing named container and monitored lifecycle.
Native Nix export/import within the existing adapter avoids provisioning a
new transport or store, while retaining its quota and termination checks.

The lease is cooperative; it is not a hard quota for arbitrary macOS daemon
writes or unrelated applications. The host evaluator is constrained by source
size, command deadlines, no IFD/builds, and monitored allocation, but host
filesystem usage can change independently. Guest project quota remains the
hard allocation boundary. On ambiguous termination (including an interrupted
host daemon evaluation or VM startup), the durable active marker and lease are
held for operator recovery; never blindly delete them. Otherwise the exact
owner is reconciled and released with measured free space and backing usage
in `~/.yardmaster/resources/abc-company/developer-reconciliation/`. The VM is
left running for fast subsequent edits. No automatic quota resizing, downloads,
blanket GC, or second toolchain store are performed.

## Results and diagnostics

Each invocation prints an absolute developer attempt directory under
`tools/fpgatool/build/nix-developer/` and an execution directory under
`tools/fpgatool/build/nix-attempts/`. The first contains source/evaluation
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
