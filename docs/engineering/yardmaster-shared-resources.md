# Shared physical FPGA and host build capacity

Applies to all worktrees on the designated MacBook. Ordinary FPGA implementation builds now take the shared scratch guard automatically; explicit capacity leases are for maintenance, provisioned toolchain operations and bounded compatibility admissions. Physical operations require current APPLEPIE authority and separate operator authorization. See the [current developer guide](../../tools/fpgatool/docs/nix-developer.md) and [storage policy](../../tools/fpgatool/docs/storage-retention.md). The cooperative lease procedure below applies to explicit maintenance; it is not a prerequisite for ordinary guarded builds.

## Common host locks

Use the same host-local directory across all checkouts: `$HOME/.yardmaster/resources/abc-company`. The operator coordinates access if an agent cannot use this directory. Do not put locks in a worktree or in a container-private filesystem. Use atomic `mkdir` on these two shared lock directories:

- `basys3.lock`: one exclusive physical Basys 3 lease.
- `build-capacity.lock`: one exclusive disk-intensive operation/reservation. This deliberately serializes expensive operations until a tested multi-reservation manager exists. Coding, read-only review and genuinely small tests can proceed independently, subject to the free-space reserve.

From the host, create the common parent using `mkdir -p`. Acquire the relevant lock by `mkdir "$HOME/.yardmaster/resources/abc-company/basys3.lock"` (or `build-capacity.lock`). Only a successful atomic creation grants the cooperative lease. On failure, do not proceed; read its owner record if present and coordinate with the current holder. An empty lock directory may mean that its owner is still writing the record; it does not mean it is available.

Immediately after acquiring an explicit capacity lease, write a JSON `owner.txt` containing the resolved absolute `workspace`, `decision: "maintenance-only"`, task and purpose, acquisition time and requested `peak_bytes`. Use its SHA-256 as `--capacity-owner-sha256`. For admission, also supply the measured inventory fields required by `storage_reclaim.admit`: `additional_retained_bytes`, `protected_bytes`, `retained_and_cache_bytes`, `accounting_complete`, `podman_includes_guest_nix`, `podman_backing_path` and, for separate backing volumes, `external_available_bytes`. Never assert completeness without measurements. Admission updates the owner digest; use the new digest. Release only your verified lease after all child work has ended.

For maintenance only, run `./fpga storage preflight --capacity-owner-sha256 "$OWNER" --peak-bytes 0`. Do not invent a positive reservation or delete unknown inputs to force admission.

The explicit leases described here are separate from the automatic ordinary-build scratch lock and its [interrupted Nix container recovery](../../tools/fpgatool/docs/nix-developer.md#execution-and-transport). Automatic recovery does not release either explicit lease or grant physical access.

Release only a lease you acquired and still own, after all related operations and child processes have finished and any evidence has been recorded. Remove your own `owner.txt` and use `rmdir` on the lock directory; never use recursive removal. If an agent crashes, a lock remains held until the operator verifies the holder and all descendant processes are stopped and explicitly authorizes recovery. Do not infer stale ownership from age, a shell PID, or a conversation becoming idle. An incomplete owner record requires operator reconciliation too. This is cooperative exclusion, not a security boundary against unrelated processes or agents that ignore the protocol.

Prefer not to hold both locks at once: finish and verify a build before acquiring the board. If an authorized operation genuinely requires both, always acquire `build-capacity.lock` first, then `basys3.lock`; never acquire capacity while already holding only the board lock. If the second acquisition fails, release the first or coordinate an explicit combined reservation without violating this order.

## Physical board lease

Maintained FPGA commands now obtain their authoritative lease from the [headless broker](../../tools/lab-broker/README.md). The existing directory reservation remains mandatory for compatibility across worktrees; a directory alone does not authorize a maintained FPGA operation. Do not use a legacy direct-access path alongside the production broker. The migration retains the reservation until all supported consumers have been audited and migrated.

Before touching the physical board, obtain the operator's explicit authorization for the intended operation or bounded nondestructive qualification batch. Acquiring a lock is not authorization. Flash writes/erases need separate explicit permission identifying their intended addresses/files and effects, including write-capable firmware that may modify flash when exercised. Camera permission remains separate and session-scoped; use actual captures only.

Acquire the board lease before USB/JTAG/UART board interaction, programming, physical test stimulus, flash access, or use of the attached board/monitor for qualification. Keep it across programming, verification, stimulus, observation and any authorized restoration. No other agent may issue these operations or change the attached display, reset or cable state during the lease. Software compilation and simulation do not require the board lease.

Record the board/device, initial known state (unknown if not independently established), intended bitstream hash, authorized test and flash scope, expected observations and recovery state. Verify bitstream hash and device identity before programming; honor required timing/hold/structural audits. Use explicit human monitor confirmation for VGA behavior, with APPLEPIE as supplementary evidence, not a substitute for required human confirmation. Record pass/fail and the exact final board/flash state, including uncertainty; if restoration is needed but not authorized, obtain permission rather than silently doing it. Inform the next owner of the state and release only once the board is quiescent and all commands have ended.

## Host-wide capacity lease

Budget (operator revision, 2026-12-09): **no fixed aggregate retained-artifact/cache ceiling; at least 20 GB actual host disk free throughout every operation.** The former 110,366,486,528-byte cap is superseded. The authoritative [storage configuration](../../tools/fpgatool/storage-policy.json) records the reserve of 20,000,000,000 bytes. Retain complete accounting, exclusive bounded reservations, and protected-evidence rules. Use decimal bytes for admission; a displayed GiB value is not interchangeable with GB. Count unique underlying storage where established; conservatively count uncertain duplication. Shared filesystem/container/VM allocations must not be treated as independent pools of free space when backed by the same host volume.

Acquire the capacity lease before large builds or HDL suites, seed sweeps, regenerating timing databases, setup/toolchain/container downloads, substantial Git worktree creation, VM growth or installation, large artifact copies, and cleanup of build/cache storage. Estimate expected peak temporary and retained growth conservatively, using actual previous comparable attempts and vendor installation requirements where available. Unknown/unbounded growth is a reason to defer expensive work until a safe bound is established.

While holding the lease:

1. Measure actual host availability, e.g. `df -k "$HOME"` (available KiB times 1024); also inspect the volume hosting any external output or backing VM image. Do not rely on old reported free space or purgeable space. Enumerate all relevant worktrees (`git worktree list --porcelain`), build trees, retained outputs, reusable caches, toolchain directories, container image/storage and VM backing files. Use host allocated size measurements, e.g. `du -sk` for roots, and container/VM storage reports where applicable. Include data not in Git and active output from existing threads. Do not sum nested directories twice or assume a sparse image's current allocation bounds its future growth.
2. Establish the aggregate retained/cache total and classify protected qualification evidence separately from disposable/reproducible outputs. Include shared and per-worktree FPGA caches, full Podman backing allocation counted once, and host Nix store/cache; do not also sum guest contents. All host allocations affect the free-space check. If accounting is incomplete enough to affect admission, stop and resolve it.
3. Admit only if current host available bytes minus conservatively bounded peak additional allocation (including temporary files, concurrent unavoidable growth and a safety margin) are at least the configured 20 GB reserve. Record and enforce separate per-operation peak and durable-growth reservations. Reject incomplete or inconsistent accounting, lease contention and insufficient guest capacity. There is no independent aggregate retention cap. Never delete protected evidence to make a build fit.
4. Use unique per-attempt output directories and explicit cache identities; do not mutate another agent's outputs or overwrite qualified runs. Check capacity during each material phase and more frequently when approaching the reserve. Stop before starting a phase that cannot fit, and stop an active operation safely if growth exceeds its reservation or threatens the reserve. Do not retry automatically, continue a sweep, or start a second large operation while the same reservation is active. Retain failure diagnostics and record the reason. Because unrelated host applications can allocate storage, a preflight check alone is insufficient.
5. Reconcile actual disk use and retained artifacts against the operation reservation and physical reserve on completion. Register newly protected artifacts and provenance; reclaim eligible outputs within your ownership according to the mandatory lifecycle. Confirm no background compiler, container, installer, or VM growth remains attributable to your operation, record final measurements, and release the capacity lease. Escalate any conflict between protected evidence, working storage and available capacity rather than silently deleting evidence or switching machines.

Do not use cleanup as a substitute for owner coordination: no broad `git clean`, Podman/Nix prune, removal of another worktree, or deletion of unidentified build/cache directories. Follow the storage retention policy for classification, required bundle contents and eviction rules. Preserve irreplaceable qualification material. Routine eligible reclamation is preauthorized and mandatory; ambiguous output remains held. Run the supported storage preflight before admission and maintenance commands when capacity requires it. See [FPGA storage lifecycle](../../tools/fpgatool/docs/storage-retention.md).

The procedure is deliberately conservative. It enables parallel source work while admitting only one physical-board owner and one expensive storage consumer at a time. The ordinary build guard now enforces shared exclusion, interrupted-execution recovery and free-space checks. No software lock or resource reservation bypasses the existing hardware authorization requirements.

## T3 Code coordination from Poor Girl's Codex

When native T3 orchestration tools are absent and the ACP MCP fallback is unavailable, check the installed `t3` CLI before declaring thread coordination blocked. The CLI was verified working from a Poor Girl's Codex Yardmaster worktree on December 1, 2026.

```sh
t3 thread list --project /Users/billie/code/billiegoose/abc-company --json
t3 thread show --messages 4 THREAD_ID
t3 thread send THREAD_ID "Coordination or handoff request" --json
```

Use `t3 thread --help` and the individual subcommand help to discover supported options. `thread send --wait --json` supports synchronous replies when appropriate; `--output-schema` supports structured output. A successful send is not an acknowledgement. Read the recipient's actual reply before releasing a coordination gate. Busy threads receive messages as their next turn without interruption.

Resolve the project using its main checkout path, not an isolated worktree. Use returned thread links in user-facing reports. Respect existing delegation restrictions, ownership boundaries and hardware authorization; do not use the CLI to bypass them. For handoff enquiries, explicitly prohibit unrelated file modifications, builds and physical hardware operations.
