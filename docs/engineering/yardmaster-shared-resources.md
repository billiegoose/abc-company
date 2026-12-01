# Shared physical FPGA and host build capacity

Applies to every ANANA worktree and agent on the designated MacBook, including the shared main checkout. This is a cooperative mandatory operating procedure until the FPGA tooling enforces equivalent admission automatically. A Git worktree does not confer ownership of the physical FPGA, flash, cameras, toolchain caches, or host disk. The operator must ensure existing threads adopt this procedure before allowing parallel hardware or build tasks.

## Common host locks

Use the same host-local directory across all checkouts: `$HOME/.yardmaster/resources/abc-company`. The operator coordinates access if an agent cannot use this directory. Do not put locks in a worktree or in a container-private filesystem. Use atomic `mkdir` on these two shared lock directories:

- `basys3.lock`: one exclusive physical Basys 3 lease.
- `build-capacity.lock`: one exclusive disk-intensive operation/reservation. This deliberately serializes expensive operations until a tested multi-reservation manager exists. Coding, read-only review and genuinely small tests can proceed independently, subject to the free-space reserve.

From the host, create the common parent using `mkdir -p`. Acquire the relevant lock by `mkdir "$HOME/.yardmaster/resources/abc-company/basys3.lock"` (or `build-capacity.lock`). Only a successful atomic creation grants the cooperative lease. On failure, do not proceed; read its owner record if present and coordinate with the current holder. An empty lock directory may mean that its owner is still writing the record; it does not mean it is available.

Immediately after acquiring, write `owner.txt` inside the directory with the agent/thread and task identity, worktree absolute path, acquisition UTC time, purpose, relevant authorization scope, and anticipated release condition. For a build-capacity lease also record the estimated peak additional physical storage, estimated final retained/cache growth, and preflight capacity measurements. Keep the lease across individual tool calls and child processes. Do not include credentials or secrets in the record.

Release only a lease you acquired and still own, after all related operations and child processes have finished and any evidence has been recorded. Remove your own `owner.txt` and use `rmdir` on the lock directory; never use recursive removal. If an agent crashes, a lock remains held until the operator verifies the holder and all descendant processes are stopped and explicitly authorizes recovery. Do not infer stale ownership from age, a shell PID, or a conversation becoming idle. An incomplete owner record requires operator reconciliation too. This is cooperative exclusion, not a security boundary against unrelated processes or agents that ignore the protocol.

Prefer not to hold both locks at once: finish and verify a build before acquiring the board. If an authorized operation genuinely requires both, always acquire `build-capacity.lock` first, then `basys3.lock`; never acquire capacity while already holding only the board lock. If the second acquisition fails, release the first or coordinate an explicit combined reservation without violating this order.

## Physical board lease

Before touching the physical board, obtain the operator's explicit authorization for the intended operation or bounded nondestructive qualification batch. Acquiring a lock is not authorization. Flash writes/erases need separate explicit permission identifying their intended addresses/files and effects, including write-capable firmware that may modify flash when exercised. Camera permission remains separate and session-scoped; use actual captures only.

Acquire the board lease before USB/JTAG/UART board interaction, programming, physical test stimulus, flash access, or use of the attached board/monitor for qualification. Keep it across programming, verification, stimulus, observation and any authorized restoration. No other agent may issue these operations or change the attached display, reset or cable state during the lease. Software compilation and simulation do not require the board lease.

Record the board/device, initial known state (unknown if not independently established), intended bitstream hash, authorized test and flash scope, expected observations and recovery state. Verify bitstream hash and device identity before programming; honor required timing/hold/structural audits. Use explicit human monitor confirmation for VGA behavior, with APPLEPIE as supplementary evidence, not a substitute for required human confirmation. Record pass/fail and the exact final board/flash state, including uncertainty; if restoration is needed but not authorized, obtain permission rather than silently doing it. Inform the next owner of the state and release only once the board is quiescent and all commands have ended.

## Host-wide capacity lease

Budget: **40 GB combined retained FPGA artifacts and reusable caches across the repository, all worktrees, and shared build infrastructure. At least 10 GB host disk free at all times.** Use decimal bytes for admission (40,000,000,000 and 10,000,000,000); a displayed GiB value is not interchangeable with GB. Count unique underlying storage where it can be established; conservatively count uncertain duplication. Shared filesystem/container/VM allocations must not be treated as independent pools of free space when backed by the same host volume.

Acquire the capacity lease before large builds or HDL suites, seed sweeps, regenerating timing databases, setup/toolchain/container downloads, substantial Git worktree creation, VM growth or installation, large artifact copies, and cleanup of build/cache storage. Estimate expected peak temporary and retained growth conservatively, using actual previous comparable attempts and vendor installation requirements where available. Unknown/unbounded growth is a reason to defer expensive work until a safe bound is established.

While holding the lease:

1. Measure actual host availability, e.g. `df -k "$HOME"` (available KiB times 1024); also inspect the volume hosting any external output or backing VM image. Do not rely on old reported free space or purgeable space. Enumerate all relevant worktrees (`git worktree list --porcelain`), build trees, retained outputs, reusable caches, toolchain directories, container image/storage and VM backing files. Use host allocated size measurements, e.g. `du -sk` for roots, and container/VM storage reports where applicable. Include data not in Git and active output from existing threads. Do not sum nested directories twice or assume a sparse image's current allocation bounds its future growth.
2. Establish the aggregate retained/cache total and classify protected qualification evidence separately from disposable/reproducible outputs. Include shared and per-worktree FPGA caches, including any reusable container/toolchain build caches. Ordinary source worktrees, installations, VM images and temporary working output still count toward the host free-space check even where their contents are outside the retained/cache budget. If the accounting is incomplete enough to affect admission, stop and resolve it.
3. Admit only if aggregate retained/cache bytes plus conservatively estimated growth are at most 40 GB, and current host available bytes minus peak additional allocation (including temporary files, concurrent unavoidable growth and a safety margin) are at least 10 GB. If either fails, choose a smaller bounded operation or obtain operator-approved cleanup of eligible artifacts first. Never delete protected evidence to make a build fit. A pre-existing over-budget or low-free-space state blocks new expensive work.
4. Use unique per-attempt output directories and explicit cache identities; do not mutate another agent's outputs or overwrite qualified runs. Check capacity during each material phase and more frequently when approaching the reserve. Stop before starting a phase that cannot fit, and stop an active operation safely if growth exceeds its reservation or threatens the reserve. Do not retry automatically, continue a sweep, or start a second large operation while the same reservation is active. Retain failure diagnostics and record the reason. Because unrelated host applications can allocate storage, a preflight check alone is insufficient.
5. Reconcile actual disk use and retained artifacts against both limits on completion. Register newly protected artifacts and provenance; clean only explicitly eligible outputs within your ownership and retention policy. Confirm no background compiler, container, installer, or VM growth remains attributable to your operation, record final measurements, and release the capacity lease. Escalate any conflict between protected evidence, working storage and the budgets rather than silently deleting evidence or switching machines.

Do not use cleanup as a substitute for owner coordination: no broad `git clean`, Podman/Nix prune, removal of another worktree, or deletion of unidentified build/cache directories. A later retention task must implement precise classification, manifests, and eviction rules; until then, preserve all identified definitive qualification material and obtain owner approval before deleting ambiguous output.

The procedure is deliberately conservative. It enables parallel source work while admitting only one physical-board owner and one expensive storage consumer at a time. The next build-infrastructure task should make these locks and capacity checks part of the supported host command path, with tests for contention, failures, stale leases, and budget boundaries. No software lock or resource reservation bypasses the existing hardware authorization requirements.

## T3 Code coordination from Poor Girl's Codex

When native T3 orchestration tools are absent and the ACP MCP fallback is unavailable, check the installed `t3` CLI before declaring thread coordination blocked. The CLI was verified working from a Poor Girl's Codex Yardmaster worktree on December 1, 2026.

```sh
t3 thread list --project /Users/billie/code/billiegoose/abc-company --json
t3 thread show --messages 4 THREAD_ID
t3 thread send THREAD_ID "Coordination or handoff request" --json
```

Use `t3 thread --help` and the individual subcommand help to discover supported options. `thread send --wait --json` supports synchronous replies when appropriate; `--output-schema` supports structured output. A successful send is not an acknowledgement. Read the recipient's actual reply before releasing a coordination gate. Busy threads receive messages as their next turn without interruption.

Resolve the project using its main checkout path, not an isolated worktree. Use returned thread links in user-facing reports. Respect existing delegation restrictions, ownership boundaries and hardware authorization; do not use the CLI to bypass them. For handoff enquiries, explicitly prohibit unrelated file modifications, builds and physical hardware operations.
