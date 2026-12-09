# Shared FPGA storage and retention

Effective 2026-12-01; capacity limits revised by the operator on 2026-12-09. Applies to every ABC Company worktree, agent, FPGA backend and shared build environment on the designated host. Extends commit `122923b` and the task 1 shared resource procedure. No deletion or hardware operation is authorized by this policy.

[Storage configuration](../storage-policy.json) defines the limits and initial protected-path registry. [Host inventory](../../../docs/engineering/fpga-storage-inventory-2026-12-01.md) records measured allocations. `storage_policy.py` provides a pure admission decision. Until integrated into the supported build commands, enforcement remains the mandatory cooperative procedure in `docs/engineering/yardmaster-shared-resources.md`; the helper does not acquire locks, scan storage, supervise builds or delete files.

## Limits and accounting

- No fixed aggregate retained FPGA artifact and reusable cache ceiling. The operator superseded the December 1 fixed baseline-plus-allowance cap on December 9. Continue recording complete retained/cache usage, protected evidence, and separate bounded peak and retained growth for each operation.
- Mandatory **20,000,000,000-byte minimum actual host free-space reserve**, throughout every operation. Check each affected host backing filesystem and guest capacity. Do not sum guest and host free space or treat worktrees as independent capacity pools.

Use allocated KiB from `du -sk`, available KiB from `df -k`, multiplied by 1024. Count proven shared underlying objects once; conservatively charge uncertain duplication, including APFS clones. Guest usage partitions the host VM allocation for classification; do not add the entire backing image again to its contents. Sparse virtual disk capacity is not physical free space. Do not credit predicted reclamation until actual measurements confirm it; guest deletion and APFS snapshots may prevent immediate physical reclamation.

| Class | Retention accounting | Disposition |
| --- | --- | --- |
| Definitive qualification and protected historical evidence | Included | No automatic eviction. |
| Ordinary successful attempts and retained failure diagnostics | Included | Bounded retention after owner release. |
| Reusable FPGA compiler, simulation, netlist, timing and dependency/build caches | Included | Evict only reproducible, unpinned, unleased entries. |
| Active attempts and transient implementation scratch | Excluded while genuinely transient | Reserve peak growth; charge durable remainder before retention. |
| Source worktrees, Git, source handoff archives, installed toolchains/images, VM OS and installed Vivado | Excluded except contained FPGA artifacts/caches | All allocations and growth still affect host reserve. |
| Unknown or mixed historical output | Conservatively charge potentially eligible bytes | Hold from eviction until classified; deny admission if no safe bound. |

For the provisional accounting method, charge the complete allocated Podman backing store once, plus host Nix store/cache and repository generated outputs across all worktrees, as in Task 2's historical inventory. These conservative charges include mixed infrastructure that may later be shown to fall outside the ordinary retention categories. Do not also charge the guest volume, image layers or container writable layers inside the measured backing store. Use the same scope for subsequent measurements, including newly created worktree output and new shared FPGA storage. Charge any other attributable or unidentified FPGA allocation not already covered. Do not infer that everything within a charged root is evictable. Refining classification may reduce measured usage, but does not create physical free space. Changes in accounting scope require documented reconciliation under the shared capacity lease. Any change to the physical reserve requires explicit operator approval.

Classification is by purpose, not file extension, age or Git ignore status. Identify actual installed Nix closures from roots and dependency closure; do not exempt the entire Nix store. Extra reusable derivations and downloaded source/build caches count. Installed container image layers are infrastructure; reusable orphaned build caches count. Inspect stopped writable layers before classification. Retained installers are caches; transient installer downloads require peak reservations. An exact model or cache needed by protected evidence is protected and counted only once.

## Definitive qualification bundles

Promotion is explicit. A checked-in qualification record references an immutable attempt and a local manifest containing relative paths, byte sizes and SHA-256 values. A new definitive bundle requires:

1. Target/board/device/backend, resolved recipe and digest, source commit and dirty state, complete staged source/dependency/asset identity, constraints and preparation scripts. Preserve actual non-reconstructible inputs; include fixture and flash prerequisite identities.
2. Compiler/backend revisions and patches, lockfiles, image digest/platform, actual tool identities, commands, effective flags and seeds, timing database fingerprint and audit. Retain exact locally generated timing models when not proven reproducible.
3. Original and transformed mapped netlists and applicable transform audits, final routed netlist or backend-equivalent checkpoint, setup/hold/resource/structural/pin/CDC reports, route logs, FASM/configuration frames or equivalent payload, packed bitstream, full hash, device ID and defined payload identity.
4. Native/HDL verification inputs and results, reference and observed outputs, simulation substitutions and exact comparison summaries. Physical qualification requires exact programmed file identity, device check, authorized scope, stimulus/asset identities, observed behavior and final/restored state with limitations. Separate simulation, physical observations and equivalent reproduction.
5. Result status, qualification level, owner, date, references to protected dependencies and explicit omissions. Explain genuinely inapplicable backend-specific evidence; missing required evidence blocks new promotion at that level.

Keep manifests, qualification records and retirement decisions in version control where practical, not bulky binaries. Existing raster checkpoints are grandfathered at their actual evidence levels: preserve registered attempt and staging trees, verification fixtures, reports and corrected timing models pending documented retirement. The canonical rebuild is reproduction evidence, not a new physical test. Do not replace the originally programmed bitstream with a separately packaged equivalent.

Repository registry paths are relative to the primary checkout discovered by `git worktree list --porcelain`. Shared evidence paths use the shared evidence section's declared base. Protected roots cover descendants; review holds also prohibit eviction and can overlap protection without double counting. Register new protected paths in all worktrees/shared storage. Missing registered evidence or digest mismatch is an integrity incident, not freed capacity. Known missing historical checkpoints are explicitly recorded; do not rebuild them merely for retention. Unlisted paths are not automatically eligible for deletion.

## Shared layout and concurrent agents

Use the existing shared resource directory `$HOME/.yardmaster/resources/abc-company`. For future build infrastructure, use one host-local store, proposed at `$HOME/.local/share/abc-company/fpga/`, with immutable `cache/<kind>/<content-key>/`, `evidence/<target>/<attempt-id>/` and private `attempts/<worktree-id>/<attempt-id>/` namespaces. This is a layout convention, not a migration performed by this task. Register legacy/alternate roots in the same inventory. Do not copy main's entire build tree into each worktree.

Cache identity includes all effective phase inputs: source or preceding-stage digest, board/device, backend/compiler pins and patches, timing database, constraints, options, relevant seed and platform/format version. Publish validated complete entries atomically; partial output stays private. Lease entries while consumed. A shared miss has a single publisher; other agents reuse the validated object or defer. Never share mutable netlists through hard links. Use immutable references to already protected objects rather than copies. Moving/deduplicating existing evidence requires explicit approval, verified hashes, complete dependency verification and durable updated locations before any original removal.

## Admission

Acquire the existing atomic `mkdir` capacity lease at `$HOME/.yardmaster/resources/abc-company/build-capacity.lock` before substantial builds, HDL suites, seed sweeps, worktree creation, toolchain downloads, cache regeneration, VM/Vivado installation, major copies or cleanup. Only one disk-intensive operation may hold the lease until a tested multi-reservation manager replaces it. Source work and bounded small tests may continue concurrently without consuming reserved capacity. No automatic stale-lock expiry; operator must verify owner and all descendants are stopped. Keep the physical board lease separate; acquire capacity first if both required.

Record owner/thread, worktree, acquisition UTC, purpose, release condition, inventory time, protected bytes, aggregate retained/cache bytes R, current host available bytes F, estimated peak additional physical bytes P and additional durable bytes D. Inventory all worktrees and external roots; measure under the lease. P includes simultaneous staging, output, downloads, decompression, test output, guest backing growth, copy/atomic-publish overlap, unavoidable concurrent allocation and safety margin. Use comparable attempts, measured phase sizes or installation requirements; final bitstream size is not a peak estimate. Unknown/unbounded growth denies admission.

Admit only with complete accounting and exclusive ownership, nonnegative consistent estimates, D <= P, and F - P >= 20,000,000,000. There is no separate ceiling on R + D. Check all affected backing volumes and guest capacity. Existing protected evidence remains protected, irrespective of its aggregate size. Low free space denies expensive work even if D is zero. Do not credit planned cleanup; obtain approval, execute eligible cleanup under its own lease and remeasure first. No silent retry, backend change or machine switch.

Recheck allocation/free space at phase boundaries and more often near limits. Stop safely before exceeding the reservation or threatening the reserve; obtain fresh admission before increasing the bound. Record failure diagnostics. On completion record actual retained bytes, peak observed growth, free space and evidence disposition; release only after children stop. The pure helper assumes real ownership and fresh totals supplied by its caller, not asserted by an unverified agent. Multiple filesystem checks remain the caller's responsibility.

## Eviction and retirement

Eviction is a separate coordinated operation. Under the capacity lease produce an exact-path dry-run with owner release, class, references, age, measured bytes, reason and expected reclamation. Resolve paths; reject symlink traversal, protected/held overlaps, unknown entries and leased consumers. Require owner/operator approval, recheck immediately before deletion, and keep a dated audit of removals and actual reclaimed bytes. No broad `git clean`, Podman/Nix prune or removal of another agent's worktree.

Candidate order: released disposable scratch; excess ordinary successful attempts (at most latest full unpromoted attempt per exact recipe/input identity, up to seven days); failed full attempts (compact after owner release within seven days, retain manifest, failure reason, relevant logs/reports, inputs and necessary reproducer for at least 30 days); then reproducible unleased cache entries by oldest recorded successful use, considering recomputation cost and shared consumers. These ages are retention targets, not automatic deletion permission. Earlier eviction of ordinary successes/caches requires exact approval; unresolved failures and necessary reproducers remain held. Unknown completion time/outcome/references require review. Active work cannot remain classified active indefinitely after its owner stops.

Historical evidence deletion is distinct from cache eviction. Require explicit operator approval of the exact bundle and dependent records, document supersession, evidence loss and any verified archive, and update protection and qualification records before removal. Under the [FPGA artifact retention policy](../../../docs/engineering/fpga-artifact-retention.md), verified reproduction makes generated bitstreams and intermediates eligible for this retirement process. Keep exact inputs and compact qualification results, including the identity of the file originally programmed. Newer successes, equivalent payloads and target retirement never automatically release registered evidence. Default is preserve and fail admission.

Retire experiments by preserving source/unique findings and recording final outcome and owner release; only expire eligible attempts and caches. Retire backends by preserving exact pins, recipes and definitive results, including Asgard's independent backend, and checking all dependencies before reclaiming installed closures or VM images. Retire completed worktrees by verifying committed/archived source, transferring evidence custody with hash checks, updating registry references and releasing cache/active leases before authorized removal. Never remove the only copy of evidence or duplicate every cache for handoff.

Historical policy: the original 40 GB total cap was replaced by a fixed baseline plus 40 GB on December 1 (see the inventory addendum). On December 9 the operator removed the fixed aggregate ceiling in favor of the physical reserve and exclusive bounded operations. Historical evidence records retain the limits applicable at their time.

## Transparent netlist compression

On macOS APFS, successful `./fpga build` runs compress retained implementation
netlists with [Applesauce](https://github.com/dr-emann/applesauce). Install it with
`brew install Dr-Emann/homebrew-tap/applesauce`. Include temporary copies in the
build's existing peak capacity reservation. In the admitted `owner.txt` JSON
record, use `"decision": "admitted"`, the resolved absolute worktree path in
`workspace`, and the measured host availability and admitted peak in
`host_available_bytes` and `peak_bytes`. Keep the rest of the admission
record described above. Builds use the matching reservation automatically.
`./fpga qualify` passes its existing verified lease identity to its build.

Each copy must fit within the unspent peak on the measured host volume and
above its free-space floor. The required space is twice the larger of the
logical and allocated size of the netlist, plus 1 MiB. The compressor holds a
host-wide lock from before measuring scratch space until staged copies have
been cleaned up. If a competing build already holds the scratch lock,
compression skips with a diagnostic. Keep the `build-capacity.scratch.lock`
file beside the lease so future builds lock the same inode.

A successful replacement preserves the file's path, bytes, owner, mode, ACL,
application attributes and access and modification timestamps. The build prints
the allocated bytes before and after each replacement. A failed compression
leaves the original artifact available, and failed builds retain their
intermediates for diagnosis.

### macOS verification, 2026-12-03 UTC

On macOS 26.7.3 with APFS and Applesauce 0.5.30, `./fpga build --target
fpgatool/vga-480p-bars` at `805f8a2` passed its implementation checks with
zero hold violations. Attempt
`fpgatool_vga_480p_bars_20261203_035534_e853a1e298104f94bfda31f7c7d36d7e`
used 128,000,000 bytes of scratch allowance within its shared capacity
reservation. Allocations are measured as `st_blocks * 512`.

| Artifact | Allocated bytes before | Allocated bytes after |
| --- | ---: | ---: |
| `pipelinec/top/top.json` | 29,364,224 | 2,101,248 |
| `pipelinec/top/routed.json` | 548,864 | 57,344 |
| `pipelinec/top/top_38041768.json` | 29,736,960 | 2,101,248 |
| `pipelinec/vga_test_bars/vga_test_bars_0CLK_b740d57f_top.json` | 29,405,184 | 2,101,248 |
| **Build JSON total** | **89,055,232** | **6,361,088** |
| `vga-480p.il` (separate Yosys verification output) | 32,792,576 | 2,101,248 |

The compressed mapped and routed JSON matched the original manifest byte
counts and SHA-256 digests. Pinned nextpnr rerouted the compressed
`top.json` in place with seed 1 and the same constraints and chip database,
writing its results to a separate directory. It reproduced FASM SHA-256
`02fec3ff95b0758164dca19d588228b9ea86b278cfe9f7d5d6c2e99a5378453a`.
Pinned Yosys exported RTLIL from the same JSON, then read the compressed
RTLIL directly at its original path. Its SHA-256 matched the pre-compression
RTLIL. All seven focused compression tests passed on the macOS host. The
pinned Linux test runner passed its two portable tests and skipped the five
Darwin-specific tests.

The review recheck at `a62d639` ran `./fpga qualify --target
fpgatool/blink --capacity-owner-sha256 "$lease_digest"` using the admitted
lease record and no compression-specific environment variables. The nested
build passed and transparently compressed four JSON netlists. They occupied
2,990,080 allocated bytes in total and all four matched the manifest byte
counts and SHA-256 digests. The contention test also confirmed that a second
direct-source build cannot enter the occupied output directory during
compression.

## Nix stage execution and lifecycle (#53)

`python3 tools/fpgatool/nix_execution.py DRV --capacity-owner-sha256 SHA
--peak-bytes P [--seconds 900] [--protect]` is the host boundary for an already
instantiated, trusted Linux derivation in the existing `fpgatool-nix` Podman
volume. Evaluation/instantiation that can allocate store paths requires its own
admission; this command deliberately does not evaluate flakes, fetch inputs,
start a stopped VM, pull images, create volumes, use a remote builder or run GC.
All outputs of the exact `.drv` are requested. Use the pinned image from
`toolchain.lock.toml`. No physical resource is accessed.

The capacity owner supplies the complete, fresh host-wide inventory in the
existing admitted `owner.txt`, not a second lease or cache budget. In addition
to the existing `decision`, `workspace`, `host_available_bytes` and `peak_bytes`,
record the integer `protected_bytes`, `retained_and_cache_bytes`,
`additional_retained_bytes`, `podman_backing_bytes`, the canonical
`podman_backing_path`, `accounting_complete: true`, and
`podman_includes_guest_nix: true`. The backing allocation is a component of
`retained_and_cache_bytes`, not an extra charge. Include host Nix, all worktree
and shared caches/evidence separately where not contained in that backing.
All growth is conservatively charged as retained; no speculative reclamation
or reuse of a high-water allocation is credited. The invocation peak is a
separate upper bound within the lease. The shared scratch lock serializes
adapter invocations and the existing compressor.

The adapter uses read-only closure probes to distinguish a warm invocation
from a missing/unverified output. A cold realization requires an enforced,
dedicated XFS project block **and inode** quota covering the complete existing
guest Nix volume, a fixed-size raw Podman backing image and verified absence
of host backing snapshots. The admission amount is the remaining hard block
quota plus 2 GiB of host writeback/termination headroom and 256 MiB of
transcript/metadata allowance. It is **not** the logical VM disk capacity.
Both the block and inode quota must have headroom; guest free space must cover
the remaining quota and diagnostic margin. The adapter validates this bound
against the operation, the entire matching lease, the actual host free-space reserve before starting a writer.

During writing, the host checks actual raw backing allocation and free space
approximately once per second (without blocking on guest SSH). It preserves
the stop margin within the admission, aborts when a limit is threatened,
removes the named container, verifies absence and flushes guest writeback
before releasing the margin. An unconfirmed flush retains an unresolved
marker. It does not credit observed reclamation or count guest allocation
again. Guest quota is a hard filesystem limit on live store allocation; the
host guard is cooperative, not an APFS hard quota or a mathematical bound on
all writeback/churn between observations. External interference, sudden
storage failure or a write burst exceeding the stop margin can still violate
physical capacity assumptions. Do not run concurrent writers, create snapshots
or clones, resize the VM or change quota while an attempt is active.

The operator may provision or adjust the existing store project quota under the shared capacity lease, with no active store writers. Verify project-tree coverage, block and inode limits and enforcement before realization. Size the hard quota from measured existing allocation plus requested headroom. Include the entire remaining quota and writer margin in subsequent cold-build reservations. A warm read-only probe does not need a quota; protected root registration does, because it writes the existing store. No second store or automatic GC is needed.

For an explicit resize, acquire the exclusive capacity lease with `decision: maintenance-only`, the absolute current `workspace`, owner identity, purpose and release condition. Establish that all store writers have stopped, including out-of-band processes. Then run:

```sh
owner="$HOME/.yardmaster/resources/abc-company/build-capacity.lock/owner.txt"
sha=$(shasum -a 256 "$owner" | awk '{print $1}')
python3 tools/fpgatool/nix_quota.py --capacity-owner-sha256 "$sha" \
  --additional-bytes 10737418240 --additional-inodes 65536
```

The example provides 10 GiB of headroom, not an additional 10 GiB on top of the previous hard limit. Select a smaller headroom for a smaller build reservation. The command verifies the matching maintenance lease, scratch exclusion, running rootless Podman machine, quiescence, backing filesystem and snapshots, project coverage, physical and guest capacity, and exact resulting hard limits. It refuses to reduce the physical reserve. If verification fails after a quota change, reconcile the actual state before releasing the lease. After successful maintenance, release that lease and acquire a fresh measured build reservation. Existing worktrees must adopt the revised policy before relying on removal of the old aggregate cap.

### Live capacity qualification (December 7, 2026)

The existing rootless Podman 5.4.2 machine retains its 100 GiB sparse raw disk.
No VM migration, second Nix store, garbage collection, external-drive writes
or physical FPGA access was needed. Under the shared lease the fresh
conservative inventory was 79,306,379,264 bytes; internal free space was
45,487,341,568 bytes; admitted additional peak and retained growth were each
8,000,000,000 bytes. Entire worktrees were conservatively charged. The original
110,366,486,528-byte cap and 20,000,000,000-byte reserve remain unchanged.

The existing Nix volume was assigned XFS project 53001, with hard block limit
26,904,088,576 bytes and hard inode limit 671,101. This initially allowed
2 GiB and 65,536 additional inodes. XFS quota reporting and project-tree
coverage were checked on the actual VM. Guest filesystem availability must
be measured at `/var`, because `df` inside the project reports quota-limited
availability. The pinned Podman parser does not support explicit tmpfs
`nr_inodes` or `noswap` mount options; size, memory, no-swap guest verification,
and process limits remain in force. The rejected container was verified
absent, and its conservative execution marker was cleared with explicit
operator authorization before retrying.

A small offline x86_64-linux derivation was instantiated under the lease and
realized with a 6,000,000,000-byte operation allowance. Cold admission required
4,587,229,184 bytes, not the nominal virtual disk capacity. Its measured
operation high-water growth was 2,727,936 bytes. The protected attempt is
`~/.local/share/abc-company/fpga/evidence/nix/abe882a0bc04461a8aae99fd963d7418`.
The repeat invocation `tools/fpgatool/build/nix-attempts/239011079e5b4572a3ffcd16411dbc7e`
was warm, had no realization phase, and measured 1,077,248 bytes of operation
growth. Both passed with verified container absence, identical output identity
and closure SHA-256 `cec1dc61b6dd37c998974aeab6c4b7170f8be6752508e388c6d493d259ce65a9`.
Final observed lease growth was 9,232,384 bytes and observed host free space
48,700,760,064 bytes. This qualifies the admission and cache lifecycle on a
small real build, not the maximum size of an arbitrary FPGA derivation.

Each phase uses a uniquely named, offline, time-limited Podman container,
with an overall attempt deadline (plus bounded setup and cleanup),
read-only root filesystem, bounded memory, process count, temporary mounts and console, and no
remote builder or automatic GC. The host records derivation, outputs, image,
volume, derivation and output closure NAR hashes, sizes, references, closure report SHA-256, and capacity observations in a unique attempt.
Interruptions and failed commands retain their diagnostic logs and manifest.
The stable sibling `build-capacity.nix-active.json` is created before container
creation. A lost create acknowledgement or unverified removal leaves this
marker in place; it blocks subsequent shared `build_reservation` and scratch
lock admissions. Retain the capacity lease and do not start other legacy
operations while this marker exists. Recovery requires the operator to verify
that the named container, all its children and pending Podman API operations
have terminated, reconcile capacity and diagnostics, and explicitly remove the
exact marker while holding the shared scratch lock. Absence at a single point
in time after a lost create response is insufficient. Never expire the marker
by age or automatically release the lease.

### Nix evidence and eviction

- Ordinary attempts live at `tools/fpgatool/build/nix-attempts/<id>` in the
  invoking worktree. The output store paths are reusable cache entries, not
  qualification claims. An invocation and its downstream consumers retain the
  shared capacity lease or arrange explicit protected custody before release.
- Explicit `--protect` selects a unique attempt in the registered shared
  `~/.local/share/abc-company/fpga/evidence/nix/<id>` namespace *before* creating
  any root. It requests permanent direct roots under
  `/nix/var/nix/gcroots/abc-company/<id>` for the exact derivation and all outputs.
  Nix retains their transitively referenced store paths. Record intended roots
  before writing, verify links and output existence, and retain closure evidence.
  A partial root operation or failed qualification remains protected, not an
  eviction candidate. This is an evidence hold, not a physical qualification.
- Promotion is explicit: bind the protected attempt, exact store identities,
  source and qualification evidence in the checked-in engineering record. A
  later ordinary attempt does not supersede protected evidence automatically.
  Until promotion is complete, hold both the original attempt and new roots.
- No store path is eligible for ordinary eviction merely because it is old,
  unnamed, or unrooted in an individual attempt. Under the shared lease, require
  an exact candidate inventory, complete reference and consumer checks,
  confirmation against **all** Nix GC roots/profiles and protected manifests,
  and explicit operator/owner approval. Unknown state, partial root records,
  referenced strict parents and unresolved operations fail closed. The advisory `ordinary_store_candidates` filter intersects explicitly proposed paths
  with a caller-supplied complete, current GC-dead inventory, independently
  excludes the registered protected closure paths, and rejects damaged or
  incomplete protected evidence. It does not authorize deletion. The adapter
  does not delete store paths, remove roots or invoke GC.
- Released ordinary host attempts follow the existing seven-day success/full
  failure limits and 30-day minimum failure diagnostics. Keep manifests,
  closure identities, relevant logs and reproduction inputs. Protected attempts
  and their roots require the distinct explicit retirement process above:
  update dependent qualification records, verify any archive, record exact
  paths and obtain authorization before removing the exact root links or
  evidence. Do not remove a protected root merely to make admission pass.
