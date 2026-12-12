# Task #89 — partial legacy backend cleanup

Status: **blocked on experimental producer migration; not Nix-only completion.**

The task worktree was fast-forwarded to main at `9b210d9` (completed #88).
Before source edits, the supported storage preflight ran under the shared
maintenance lease. Internal available space was 33,053,204,480 bytes before
and 33,051,754,496 afterward; external space was 30,213,337,088 bytes throughout.
No eligible artifacts were reclaimed. Unreleased worktrees and an unsafe or
missing fixture attempt record were held. Both pools remained above 20 GB.

## Completed deletions

- Removed the retired monolithic kitchen-sink source and its compiler-test
  inventory entry; the linked machine, aliases, reusable components and historical
  evidence remain unchanged.
- Removed the unreferenced container build-directory helper.
- Removed obsolete named-attempt integration and its exclusive compiler and
  acceptance recording helpers from the retained experimental raster adapter.
  The active experiment's existing pack gate is unchanged. The canonical Nix
  acceptance implementation and its transform/resource checks are retained.

## Remaining live dependencies

The completed #84 task established explicit development modules, but its
`tools/fpgatool/docs/nix-t11-command-inventory.md` explicitly deferred these
producer migrations to T11. Removing the remaining scripts now would break
maintained commands. The following are outstanding:

| Caller | Required replacement |
| --- | --- |
| Raster `fpga/tool.py` and `demand_tool.py` | Immutable staged source and asset closure through the shared Nix development graph, preserving corrected timing and memory audits; publish exact accepted artifact and report identities. |
| Raster `fpga/reseed.py` | Reuse the exact mapped bundle with typed seed, timing-ripup and timing-weight options, and gate packing on the corresponding accepted route. |
| Amber `experiments/amber-components/build.py` | Preserve all parameterized overlays, static/boot/flash/runtime variants, padding selections, font/entrant/MMCM checks and required clocks through shared stages. |
| `experiments/entrant-bram-probe/build.py` | Explicit variant-specific transform selection and physical BRAM checks instead of copied and rewritten shell profiles. |
| Raster Vivado benchmark | Consume and validate the immutable Nix elaboration bundle rather than mutable legacy RTL handoffs. |
| `toolchain/build-font-demo-with-corrected-timing.sh` | Typed development recipes for both font variants, preserving route seed selection, corrected DB and final timing/BRAM gates. |
| Unregistered diagnostic and original demo sources | Verified explicit development modules and updated maintained command documentation. |
| Additive reference/checkpoint experiments | Verify shared-stage replacements preserve exact ownership and failure semantics before deleting direct experiment scripts. |

`run_raster_openxc7`, `build-pipelinec.sh` and the split raster scripts remain
live. The legacy final timing validator is also still called by the font
wrapper. Native simulation, test setup and shell callers still use the pinned
compiler checkout helpers; these are not dead code. The private Vivado backend
was left byte-identical because its execution scripts are part of the enrolled
private-input identity. Do not silently invalidate that enrollment to delete an
unused handoff branch.

No experimental replacement is claimed verified, and the final Nix-only
architecture acceptance criteria remain unmet. Do not retire the remaining
producers or weaken their acceptance gates merely to satisfy a reference audit.

## Verification

- 148 selected host tests passed: fpgatool, source build, raster timing,
  UART font mapping, Vivado backend/Nix/private identity, storage reclamation,
  Python source closure and CLI. Hardware commands in these unit tests were mocked.
- `./fpga targets --check`: all 21 targets validated against the Git-backed flake.
- Repository-wide executable reference search found no remaining references to
  the deleted helpers. Kitchen-sink source-name references are retirement guards
  or historical documentation.
- `git diff --check HEAD` passed. No physical hardware operations or new
  bitstream builds were performed. Compiler pins, timing database inputs,
  Asgard, and protected historical evidence were not modified.

## Continued migration: staged development and entrant BRAM probes

The typed development graph now accepts explicitly enumerated generated-source
snapshots. Attempt-directory names are excluded from the logical recipe. The
snapshot rejects unsafe inputs and generated receipts, and uses the bounded Nix
executor and existing capacity guard. Typed routing seed, timing rip-up, and
placement timing weight preserve elaboration and mapping derivation identities
while invalidating route, acceptance and packing. Raster lane acceptance is
shared with the original experimental caller.

The entrant probe's three variants now use the common staged graph, with
explicit padding selection/count, normalization, corrected RFV2 timing, direct
100 MHz board clock and variant-specific BRAM geometry/pin checks. The producer
publishes only an accepted packed export and retains its original output name.
No generated legacy shell scripts are used by this producer.

| Build | Modeled MHz | Hold violations | Bitstream SHA-256 |
| --- | ---: | ---: | --- |
| Staged Blink, seed 2, timing weight 20 | 261.0966 | 0 | `adbc81d721855614ec23f77a84eaee392e1a858baf38bf1d401d821b2b5923b9` |
| Entrant wide, seed 1 | 145.4969 | 0 | `46e0f9d958d0494249d3c893425f5a580cc88c128090fce0fd6d00b6a3f32605` |
| Entrant bytes, seed 1 | 120.8605 | 0 | `a2d3a3488470cc23b3e4aa41df4ebbd901725301245736d71cdece283c1a8692` |
| Entrant split, seed 1 | 134.9164 | 0 | `4f5aee919664b09c3b373b5e5582f8520cd14c150129dcf3c9d2061d76d84de5` |

All three entrant invocations passed the typed acceptance and device-identity
gates. These are modeled implementation results, not vendor signoff or new
physical qualification. No board access occurred.

A staged raster-scene graph evaluated, but cold realization was refused before
synthesis by the raster profile's 8 GiB minimum remaining project quota.
Observed guest project 53001 usage was 41,850,298,368 of 45,047,255,040 bytes
(3,196,956,672 bytes remaining), with 50,008,211,456 bytes free in the guest
filesystem. Supported guest maintenance refused a backing-volume mismatch;
native store reclamation refused unresolved protected archive
`task85-bd62bf1`. Neither protection was bypassed and no quota was changed.
The legacy raster, Amber, font wrapper, Vivado benchmark and checkpoint
migration remain open; the remaining backend cannot yet be deleted safely.

## Subsequent retirement-first disposition

The operator explicitly redirected the task from migrating obsolete experiments to retiring them. The earlier blocker inventory above is retained as historical context, not the current disposition.

- Entrant BRAM probe: migrated to immutable typed Nix development stages in `da751f1`; wide, bytes and split variants passed build acceptance and packing.
- Raster ROM, dynamic rectangle/stripes, scene and demand board-build paths, legacy reseeding, and Amber board-build variants: retired. Simulation, export and reusable staging functions remain.
- Standalone UART font board demos, filesystem SPI probes, file-bus and shared-clock probes: retired in `dae317e`; shared modules and useful simulation fixtures remain. The font-reader compiler fixture remains.
- Generic PipelineC wrapper and split legacy raster implementation scripts: deleted. Relevant wrapper tests now inspect the canonical implementation stages; historical timing-report validation remains available.
- Mini-filesystem UART shell and bespoke raster Vivado benchmark: explicitly retired at operator direction, including their exclusive recipes, scripts and tests. Shared MFS1, live flash, JTAG and Vivado enrollment/execution infrastructure remain.
- Historical additive physical-checkpoint research remains a distinct experiment family pending the final scope audit. Asgard is outside the fpgatool backend retirement.

Verification: 89 targeted FPGA tooling tests and 11 raster image/workspace tests passed. A further shared-subsystem run completed 107 tests with four skips and no failures. All 21 registered targets validated. Production preparation completed for both pre-retirement and post-retirement sources; the runtime entry and four principal firmware modules were byte-identical. This is not a fresh routed-bitstream qualification. The wider host raster test run encountered a missing distutils dependency in the local compiler environment. The guest quota prevented a fresh large raster implementation; neither storage admission nor acceptance policy was relaxed. The mini-filesystem build failed before the decision to retire that experiment, and no success is claimed for it.
