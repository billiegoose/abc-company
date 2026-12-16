# T11 command and caller inventory

> Historical migration inventory, not a current command reference. The deletion and retirement decisions were completed by #87–#89; see the [current target catalog](../../../docs/targets.md) and [development recipes](nix-development-recipes.md).

Audited at task #84, based on `176e9e7` (#83), including tracked Python, shell,
Nix and Markdown callers. This is a removal gate for T11, not a retirement of
experimental functionality. Historical records are immutable. No physical
hardware was accessed for this inventory.

## Supported CLI routes migrated in #84

| Command family | Authoritative implementation | Required behavior |
| --- | --- | --- |
| `fpga build SOURCE`, `build-prod SOURCE` | Registry source selection → canonical Nix named graph | Every registered board entry; matching board, explicit backend and applicable `--comb`; unsupported/conflicting selections fail |
| `fpga build --target ID [--backend openxc7\|vivado]` | Same canonical graph; Blink/parity backend counterpart selection | Existing aliases; clean release input checks; no duplicate recipes |
| `fpga build SOURCE --recipe MODULE [--stage STAGE]` | Typed ephemeral development module → common OpenXC7 stages | Both synthesis modes, seed, timing model, constraints, ordered mapping transforms, immutable sources and exported identities |
| `fpga build .#packages.x86_64-linux.NAME` / `.#checks...` | Existing offline bounded developer executor | Tracked edits, stage caching, hard guest quota, monitored free-space reserve, exact host output copies |
| `fpga run SOURCE [--recipe MODULE] [--backend BACKEND]` | Build through Nix, then existing volatile loader | APPLEPIE authority remains mandatory; no programming on failed build |
| `fpga sim SOURCE`, registered UART capture and raster HDL verifiers | Shared Nix simulation stages (#83) | Host presentation/native Python simulation retained; not legacy bitstream orchestration |

The public Python `targets.build_target` uses Nix. The old implementation remains
as `targets.build_legacy_target` solely for the T11 deletion boundary and its
legacy regression tests. It has no production caller. `fpgatool.build_legacy_locked`
and its CLI call have been removed. No replacement calls `build-pipelinec.sh` or
`run_generic_named`.

## Remaining experimental producers: preserve and migrate in T11

Paths below are repository-relative. Commands under raster-engine run from that
project unless the full `projects/raster-engine/` prefix is supplied. Each row
represents the complete parameterized family, not just the example spelling.

| Producer / documented commands | Existing implementation dependency | T11 preservation requirements |
| --- | --- | --- |
| `projects/raster-engine/fpga/tool.py build` and `build --dynamic rectangle\|stripes\|demand\|scene`; matching `load`/`program` commands | `build_scene` reads and rewrites `toolchains/fpgatool/toolchain/build-pipelinec.sh`; stages a scene/font and builds through its generated wrapper | Keep source/scene/font selection, dynamic configuration, corrected RFV2 model, explicit registers, padded BRAM transforms and complete final timing/data-lane checks; separate build from volatile/persistent hardware actions |
| `projects/raster-engine/fpga/demand_tool.py` / `tool.py --dynamic demand` | Delegates to `build_scene`; retains isolated RFV2 timing/resource checks and exports reports | Preserve demand-font source and scene/font selection, BRAM lane checks, no-DSP limitation, source/export identities |
| `projects/raster-engine/fpga/reseed.py SEED [--timing-ripup] [--timing-weight N] [--pack]` | Replays generated `top.sh` against retained mapped scene JSON | Keep unchanged mapped/source checks, alternate seed and explicit router options, corrected DB, passing-timing packing gate; extend typed route options before deleting this workflow |
| `projects/raster-engine/experiments/amber-components/build.py build` and `firmware` | `run_board` → `implementation.run_raster_openxc7` → shared legacy split scripts | Preserve `--seed`, `--output`, `--scene`, `--scene-radii`, `--rdc2`, `--rdc2-static`, `--staged-vbi`, `--max-staged-scene`, `--buffer-bram-inputs`, `--cold-only`, boot curves/descriptors, flash curves/descriptors/codepoints/palette/entrants/all, lease/reload/distinct-cycle and switch probes; exact prepared assets/overlays, transforms and four required clock roles |
| `projects/raster-engine/experiments/entrant-bram-probe/build.py [--variant wide\|bytes\|split] [--seed N] [--output NAME]` | Creates a modified raster map profile, directly calls legacy elaborate/map/pack scripts | Preserve probe source selection, corrected timing DB, explicit registers and variant-specific transform behavior; migrate transformation intent explicitly, without recreating shell-text patching |
| `projects/raster-engine/scripts/vivado-benchmark/run.py OPENXC7_ATTEMPT VIVADO_ATTEMPT` | Reads a legacy raster attempt's staged HDL/layout; uses the shared private `VivadoContainer` | Preserve exact upstream input fingerprint, explicit synthesis threads/flattening, batch/memory/file-size limits, optional guest-native workdir, bounded report export and setup/hold/resource/pin/clock/DRC evidence; consume the Nix elaboration artifact contract before removing legacy attempt layouts |
| `toolchains/fpgatool/toolchain/build-font-demo-with-corrected-timing.sh [--packed]` in pinned shell | Direct `build-pipelinec.sh` caller | Keep both font-v2 sources, `PIPELINEC_OPEN_TOOLS_SEED` (default 2), isolated corrected DB and final timing gate. These are experimental recipes; do not restore their retired board registrations |
| Unregistered diagnostic sources in `platform/fpgatool/examples/`: `mini_filesystem_demo`, `mini_filesystem_spi_probe`, `mini_filesystem_spi_engine_probe`, `font_v2_file_reader_probe`, `shared_ram_clock_probe`, `file_bus_probe` | Former direct-source compiler CLI | Explicit development recipe workflow is available now. T11 should capture each maintained command's closure, board clocks, assets and original synthesis/timing settings in local modules; keep native/source tests. `docs/mini-filesystem.md` documents the old `build ... --comb` spelling |
| Original standalone `led_chaser`, `fault_reporter_demo`, four UART font demonstration sources | Former direct-source compiler CLI | Explicit development inputs remain available for useful comparative/source experiments. Maintained led-chaser target is the linked machine; retired registrations stay retired. Preserve independent tests and historical evidence |
| `platform/fpgatool/experiments/additive/reference-openxc7.sh`, `locked-openxc7.sh`, `resume-openxc7.sh` | Direct Yosys/nextpnr/chipdb shell runs | Preserve A/AB/ABC benchmark and checkpoint experiments, seed and frozen parent inputs, route/pin/frame ownership audits; failing OpenXC7 ownership gate stays failing |
| `platform/fpgatool/experiments/additive/reference-vivado.tcl`, `locked-vivado.tcl`, `prebound-vivado.tcl`, `standalone-vivado.tcl`, `pack-vivado.tcl`, `export-vivado.tcl`, `trace-vivado-ce.tcl`, `replay_warm.py`, `replay_strategy.py`, `admit_sequence.py` | Pinned private Vivado runtime and experiment-specific replay | Retain offline immutable installation identity, source/planned attachments/constraints, frozen checkpoints, frame/transition audits and separate hardware authorization. Maintained Nix strict-additive integration already exists; compare contracts before consolidating |

Simulation-only `prepare`, `simulate`, and `simulate-file` actions in the Amber
script, raster `tool.py sim`, and native tests are retained. Their HDL compilation
uses #83's Nix simulation adapter; input-generation and presentation are useful
host code, not a reason to retain a second board compiler. `export`, `backend.py`
uploads and font/scene generators produce inputs or use hardware; they are not
FPGA synthesis engines and remain outside compiler deletion.

## Python/shell deletion boundary

| Symbol/file | Current callers | T11 action |
| --- | --- | --- |
| `implementation.run_generic_named` | Retained `targets.build_legacy_target`; mocks in build-manifest, compression and raster legacy tests | Remove after public Nix regressions and experimental script replacements pass; replace implementation-specific tests with artifact contract checks. Preserve shared acceptance/identity helpers consumed by the maintained Nix adapter |
| `implementation.run_raster_openxc7` | Amber `run_board`; retained generic implementation preparation branch | Migrate Amber parameter families before deleting; keep exact transforms/timing/resource checks |
| `implementation.run_openxc7_phase` | Retained `run_generic_named` only | Remove with the legacy orchestrator; common Nix stage adapters remain |
| `toolchain/build-pipelinec.sh` | Corrected-font script; raster `build_scene` reads/rewrites it; wrapper text tests in `tests/test_fpgatool.py` | Replace both real callers; then delete wrapper and obsolete wrapper-text tests |
| `toolchain/raster-engine/{elaborate,map,route,pack}.sh` | Legacy raster orchestration; entrant probe copies/modifies the profile | Replace producers first; keep common `toolchain/openxc7` stage ABI, transforms and acceptance implementation |
| `vivado_backend.run_vivado` and its legacy elaboration entry | Retained `build_legacy_target` only; implementation-specific tests | Remove the obsolete orchestration, preserving `VivadoContainer`, `stage_rtl(native=True)`, acceptance and identity helpers used by `vivado_nix.py`, `vivado_identity.py` and the raster benchmark |
| `fpgatool.container_build_dir`, `validate_final_timing` | No remaining production callers; old wrapper tests | Eligible for T11 deletion with obsolete tests. `build_dir` still serves simulations; `bitstream_path` still supplies doctor's historical stem-path display, which T11 must update |
| `ensure_pipelinec`, `podman_base`, native runtime preparation | Native Python simulation, test/setup runners, toolchain shell, remaining experiment producers, retained legacy helpers | Do not delete wholesale. Preserve native simulation/test setup and separate useful pinned-shell helpers from obsolete board elaboration. Nix bitstream builds no longer call `ensure_pipelinec` |
| `targets.build_legacy_target` | Legacy implementation tests in `test_build_manifest`, `test_netlist_compression`, `test_raster_build_target` | Delete with legacy helpers; public named dispatch no longer enters it |
| `projects/asgard` and `toolchains/asgard/toolchain/build-pipelinec.sh` | Dedicated historical Asgard backend | Explicitly excluded: preserve independent pins and evidence |

Audit commands for T11 (run from root):

```sh
rg -n 'run_generic_named|run_raster_openxc7|run_openxc7_phase|build_legacy_target|build_legacy_locked' tools projects
rg -n 'build-pipelinec.sh|raster-engine/(elaborate|map|route|pack)' tools projects
rg -n 'fpga(tool)?(\.py|\.sh)? (build|run)|fpga/(tool|demand_tool|reseed).py' --glob '*.md'
```

Do not turn the retired monolithic kitchen sink into a maintained experiment
recipe. Its only maintained replacement is `fpgatool/kitchen-sink-composed`
through the existing aliases. Do not rewrite historical commands/evidence as if
they already used Nix. Update live workflow documentation when its T11 replacement
is validated; retain an explicit pointer to the old evidence.
