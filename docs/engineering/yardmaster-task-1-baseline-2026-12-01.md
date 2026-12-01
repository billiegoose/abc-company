# Yardmaster task 1 — baseline and outstanding-source handoff

Date: 2026-12-01. **Gate status: awaiting shared-checkout owner acknowledgement.** This is a coordination record, not a new hardware qualification.

## Verified baseline

The dedicated task worktree started clean at `0d9643c9c13eccadf5b86f5b7f268a724fb7df24`. The shared checkout at `/Users/billie/code/billiegoose/abc-company` is on `main` at the same revision. `git rev-list --left-right --count main...origin/main` returned `0 0`; `git ls-remote origin refs/heads/main` independently returned the same SHA. The older board brief's two-commits-ahead state is superseded.

Runtime font cold loading (`5174e17`), layout-compatible hot replacement (`6190ab6`), and canonical firmware consolidation (`0d9643c`) are already committed. The maintained build command is `./fpga build --target raster-engine`. Do not reimplement these features or resurrect the intermediate targets as part of closeout. Layout-changing coordinated scene/font publication is outside the recorded hot-replacement qualification.

The [entrypoint inventory](../../tools/fpgatool/docs/build-entrypoints.md) and [reproducible-build proposal](../plans/2026-11-29-reproducible-fpga-builds.md) are transferred byte-for-byte from the shared checkout. They are historical planning inputs, not current implementation contracts. The board's later decisions take precedence: discoverable target directories with `target.toml`, separate recipes/results/qualification records, the existing canonical production raster recipe, and explicit physical qualification of the 25 board examples (three additional harnesses are simulation-only). The fault reporter demo is still a candidate in the handoff, not a tracked source at the baseline. Keep its registration dependent on the diagnostic refactor handoff.

## Outstanding source disposition and ownership

The accompanying [exact per-file manifest](yardmaster-task-1-source-handoff-2026-12-01.json) enumerates every modified or untracked non-ignored file in the shared checkout at capture: 21 modified, 189 untracked, no staged changes, 40,992,662 source bytes. The archive contains the complete file bytes, binary-capable tracked patch and original porcelain status. Its contents and the shared source hashes were verified before and after capture. No file in the shared checkout was changed, staged, stashed, removed or reset.

The shared-checkout owner retains custody of all original changes until acknowledging transfer. The receiving owners below are designated by task scope; they are **proposed assignments, not acknowledgements from those agents**. Yardmaster must not treat the gate as passed simply because the snapshot exists.

| Manifest group | Files | Receiving owner / disposition |
| --- | ---: | --- |
| `task-1-planning` | 2 | Task 1 agent: transferred unchanged and committed with this record. Recipe implementation owner consumes these planning inputs after the gate. |
| `engineering-guidance` | 2 | Engineering-rules / shared diagnostic refactor owner: preserve both AGENTS changes; review and commit together, retain workspace-wide applicability and correctness-by-construction guidance. Do not overwrite either original. |
| `seven-segment-refactor` | 9 | Shared seven-segment / fault-reporter refactor owner: transfer five flash demos, UART diagnostics, the new fault reporter demo, and both modified tests as one reviewable group. Run focused compiler and diagnostic tests and retain explicit authorization boundaries for physical testing. |
| `historical-raster-records` | 2 | Runtime raster qualification closeout owner: preserve the November 19 timing investigation and November 28 filesystem handoff as dated historical evidence. Label the old resume point and authorization claims as superseded; investigate referenced historical artifacts rather than claiming they are retained. |
| `moving-endpoint-removal-review` | 193 | Abandoned moving-endpoint removal owner: archive the abandoned experiment and review mixed changes against the committed baseline before removal. No blanket deletion by filename. Preserve qualified evidence and independently useful changes pending explicit review. |
| `experimental-simulation-review` | 2 | Moving-endpoint removal owner, with build-infrastructure owner review: word-level HDL translation option in `simulation/build-hdl.sh` and `simulation/elaborate.py`. Keep out of the maintained build flow until a surviving consumer and its tests establish a reason to promote it. |

The moving-endpoint group includes the complete untracked endpoint-banks analysis, scripts, tests, fixtures and experimental FPGA modules, and all nine modified raster files. Some changes are mixed: `fpga/tool.py` includes general timing and cache options as well as the fixed-radius experiment; `fpga/demand_pixels.py` adds a palette-reader injection point; `scripts/test.py` changes the test registry and fixture generation; `demand_verify.py` changes reference rendering; `scripts/audit_synchronizers.py` may be reusable. The removal owner must review these explicitly with the build/qualification owner and report any proposed retained hunks separately. Do not import the experimental test registry wholesale, and do not remove committed `firmware/` modules simply because their names contain `moving`. The canonical production firmware is authoritative. The archive is preservation, not permission to promote any experimental changes.

## Handoff procedure and release condition

1. The operator or current shared-checkout owner identifies active threads and acknowledges the exact per-file manifest and receiving owners. Direct T3 thread coordination was attempted, but the `t3_thread_list` command was unavailable and the ACP MCP fallback environment was absent. No acknowledgement was obtained by this agent.
2. Before handoff, compare current shared checkout HEAD, index, status and per-file hashes with the manifest; if any differ, preserve a new version and reconcile with its owner. Never assume this captured snapshot includes later edits or ignored output. Confirm active work and any additional artifacts with the owner.
3. Receiving agents start from the agreed committed baseline (including task 1 after integration). Verify the archive SHA-256 against the checked-in manifest, test the ZIP, and verify each extracted file hash. Extract into a temporary directory first. For modified files, review the recorded `tracked.patch` and apply only explicitly assigned hunks against the recipient's base, using `git apply --check` before application; do not copy full file contents over newer work. For untracked files, copy only selected reviewed files after confirming the destination does not exist. Record accepted files, rejected hunks, conflicts, and the receiving commit or explicit archive-only disposition. The archive is not an automatically applied patch.
4. The shared-checkout owner alone coordinates reconciliation of the originals. For task 1's two planning documents, identical bytes in the handoff commit establish a transferred copy, not authorization to delete the untracked originals. After owner approval, arrange integration of the task branch and reconcile those paths deliberately; untracked-file collisions may otherwise prevent a fast-forward. Do not run a broad clean, reset, stash or checkout against the shared tree.
5. The operator confirms that owners have acknowledged their assignments, original work is either retained or explicitly released, and the [shared resource procedure](yardmaster-shared-resources.md) is adopted by all participating agents. Only then release the dependent worktree gate. Keep blocked status until acknowledgement; if an owner cannot be reached, escalate to the operator rather than inferring abandonment.

## Protected qualification evidence

Read-only SHA-256 checks in the shared checkout passed for all 11 entries in the staged-VBI qualification fingerprint table, including staged sources, font, constraints, toolchain lock, corrected timing database, original/transformed netlists, routed netlist, FASM and bitstream. The following three definitive bitstreams also match their respective checked-in records:

| Shared-checkout-relative bitstream (under `tools/fpgatool/build/basys3/`) | SHA-256 |
| --- | --- |
| `rounded_rdc2_staged_vbi_v1/raster-rounded-1080p60-basys3.bit` | `de4af5aec4acc95be1b27c010c3532db666c79c3bbbf102c78301ecc566fd1c2` |
| `runtime_font_cold_seed1_1796071141/raster-rounded-1080p60-basys3.bit` | `87c21590dcdca65b1cf0bc3de6ce86e19afc11aa00b7ceaf8d2bfd4e1973ab40` |
| `runtime_font_hot_seed4_1796077707/raster-rounded-1080p60-basys3.bit` | `fe7ffd97a150e25850027291e5ac90970ae3ea44c2d4757274da50c413225a4f` |

The records are [staged VBI](raster-staged-vbi-qualification-2026-11-30.md), [cold RFV2](raster-runtime-font-qualification-2026-11-30.md), and [hot RFV2](raster-hot-font-qualification-2026-11-30.md). Preserve their entire associated attempt directories, source staging, manifests, route inputs, timing reports, reference captures, replay logs, audit results, and corrected timing model until the retention owner has inventoried and explicitly protected the necessary evidence. Preserve the canonical consolidation's reproduction evidence as well. This pass did not inventory every ignored output or recheck every cold/hot intermediate hash; it did not run physical tests. Existing historical records explicitly note that some superseded build outputs were not retained. Missing historical artifacts are not evidence of a new failure.

At inspection, host free space was 61,946,396 KiB (about 59 GiB); the shared fpgatool build directory occupied about 17 GiB, and the task worktree directory about 22 MiB before this handoff. These are measurements, not a complete host-wide cache accounting or build reservation. No expensive operation was admitted.

## Coordination access update

The installed T3 CLI subsequently proved usable for listing, reading and messaging project threads despite the absent MCP fallback. See the T3 coordination section of the shared resource procedure. The thread list showed no other running project thread at inspection. Relevant original thread histories were recovered and explicit handoff requests were issued; actual owner acknowledgements remain necessary before releasing the gate.
