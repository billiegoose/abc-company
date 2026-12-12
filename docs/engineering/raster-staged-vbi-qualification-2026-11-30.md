# Seamless RDC2 scene replacement — 2026-11-30

## Milestone status

Physically qualified on Digilent Basys 3 at 1920×1080, 60 Hz. The operator confirmed the new firmware works correctly after the previously observed black-frame blink during live editing. This is the raster-engine stopping point before repository, build-tool and infrastructure work. The staged-VBI implementation is the definitive checkpoint. Historical build artifacts are not retained; their source history remains in Git. The new firmware is loaded into volatile FPGA SRAM; a power cycle may restore an older configuration.

## Architecture

The filesystem is no longer on the critical path of a scene transition. Three independent stateful hardware actors communicate through explicit requests, responses and ownership transfers:

- `fpga/scene_file_ingest.py`: resolve the named immutable scene, transfer its bytes to ordinary RAM, check transfer bounds and counts, release the file handle. An unchanged active digest bypasses transfer.
- `fpga/scene_ram_commit.py`: accept an immutable RAM-resident submission, validate it through the existing RDC2 decoder, wait for the retirement window and exclusive lease, replay bytes into the existing five raster asset memories, publish only after complete replay. Check returned addresses and bound each read pass to 30,000 clocks.
- `fpga/staged_rounded_assets.py`: arbitrate a single 32 KiB byte-wide staging RAM between ingestion and submission. A future program or CPU can replace the file producer without changing the raster commit protocol. This is an ownership contract, not yet a general-purpose capability or memory-protection implementation.

The old scene remains active throughout ingestion and validation. The pixel domain offers a retirement window during the first 1,024 pixel clocks of visible row 1079. Late submissions defer to a later frame. Actual copy admission additionally requires the acknowledged exclusive asset lease and an early-VBI grant (rows 1080–1081). The next frame can bootstrap during rows 1080–1119, leaving five blanking rows before visible output. The five renderer asset memories remain single-buffered. Existing row packet ping-pong buffers and font storage are unchanged.

## Timing and resources

At 74.25 MHz there are 49,500 renderer clocks in the 45-line vertical blanking interval. A maximum-length RDC2 submission (25,852 bytes) took 25,862 native simulation clocks from exclusive grant to readiness, approximately 348.31 µs. This leaves nominal VBI margin of 23,638 clocks before accounting for lease and scanout startup. Physical flash payload arrives at one byte per 20 renderer clocks; staging removes that latency from the commit deadline.

Final routed setup: 154.25 MHz pixel and 87.39 MHz renderer (required 148.5 and 74.25 MHz). Zero reported hold/min violations. Audited ordinary BRAM data lanes; staging uses exactly eight RAMB36E1 blocks with no parity inputs, parity outputs or cascades. Total audited resources including hold-repair LUTs: 7,731 LUTs, 7,176 FFs, 20 RAMB36, 2 RAMB18, zero DSP. All 90 DSP slices remain available.

## Qualification

- 13 native decoder, prior loader and staged loader tests passed. Includes maximum-length replay, no-op digest, malformed candidate preserving the active scene, and out-of-order RAM response rejection before copy.
- Ordinary distinct-scene compiled HDL: four replacements, 24,414 exact ordered asset writes including boot, 22 exact admitted frames, 47,692,800 checked active pixels, no faults. One startup black frame and zero replacement black frames.
- Maximum-length distinct-scene compiled HDL: four replacements, 31,870 exact ordered asset writes including boot, 22 exact admitted frames, 47,692,800 checked active pixels, no faults. One startup black frame and zero replacement black frames. The maximum-length fixture extends Amber Components with unreferenced Unicode scalars, preserving its rendered pixels; it stresses transfer capacity rather than worst-case composition complexity.
- Both HDL tests require no interrupted visible frames after first admission and no replacement writes outside VBI. Reloads include a request at the final visible pixel. Physical QSPI transport is replaced by a file ROM in these tests; native and HDL tests do not measure actual flash throughput.
- Initial maximum-size HDL build encountered an internal Verilator fault with a larger ROM. Compact ROM with procedurally generated unreferenced scalar tail passed; exact expected file bytes are still checked against every asset write.
- Physical memory audit, setup and hold passed. Device-specific bitstream packed and hash checked, then successfully loaded via volatile programming. Operator confirmed successful live editing/upload on the monitor. This is visual qualification, not an instrumented hardware pixel comparison or a physical maximum-size stress test.

## Reproduction and artifact retention

From `projects/raster-engine`:

```sh
python3 -u scripts/test.py --hardware --native-test fpga.test_demand_loader.DemandLoaderHardwareTests --native-test fpga.test_demand_assets.RoundedAssetHardwareTests --native-test fpga.test_staged_rounded_assets.StagedRoundedAssetTests
python3 -u experiments/amber-components/build.py simulate-file --rdc2 --staged-vbi --scene paint --distinct-cycle --output rounded_rdc2_staged_vbi_recheck
python3 -u experiments/amber-components/build.py simulate-file --rdc2 --staged-vbi --scene paint --distinct-cycle --max-staged-scene --output rounded_rdc2_staged_vbi_max_recheck
python3 -u experiments/amber-components/build.py firmware --rdc2 --staged-vbi --buffer-bram-inputs --seed 4 --output rounded_rdc2_staged_vbi_rebuild
```

Use unique output directories. The bitstream used in physical qualification was `tools/fpgatool/build/basys3/rounded_rdc2_staged_vbi_v1/raster-rounded-1080p60-basys3.bit`, SHA-256 `de4af5aec4acc95be1b27c010c3532db666c79c3bbbf102c78301ecc566fd1c2`. The original run recorded a local qualification manifest and physical reports. The historical `rounded_rdc2_live_v1` bitstream is superseded and its build artifacts are disposable; its recorded SHA-256 was `053682b9d876d045c761af0c9f0c26b335a0be99be6516c3bfbbabae1b2b89d1`. Omit `--staged-vbi` to select the old architecture. RDC2 file format and editor upload API remain unchanged. From the repository root, use `./fpga load <bitstream> --board basys3` for volatile programming.

## Deferred work

General-purpose program-produced scenes and enforced immutable submission capabilities, instrumented physical maximum-size testing, and fault-injection during the destructive VBI replay are future work. A replay failure cannot restore the overwritten single-bank assets; the implementation must not publish a partial scene. Preserve the validated staging/lease interfaces when reorganizing build tooling. Do not assume seamlessness for the historical non-staged firmware.

Local compiled HDL evidence directories: `rounded_rdc2_staged_vbi_v1_sim_sim`, `rounded_rdc2_staged_vbi_max_v2_sim`.

## Exact qualified implementation recipe

This section records the actual November 30 implementation, not a proposed replacement flow. Preserve its semantics when consolidating FPGA entry points and build infrastructure. At initial qualification, the staged source and intermediates documented the exact run. See the reproduction result below for the later maintained build.

### Entry points and source specialization

- Editable hardware top (relocated after qualification): `projects/raster-engine/firmware/fpga/rounded_top.py`.
- Build driver: `projects/raster-engine/experiments/amber-components/build.py`, action `firmware`, function `stage_firmware()`.
- Actual qualified compiler entry: `tools/fpgatool/build/raster-engine-source/rounded_rdc2_staged_vbi_v1/raster_rounded.py`.
- Actual specialized hardware top: `tools/fpgatool/build/raster-engine-source/rounded_rdc2_staged_vbi_v1/fpga/rounded_top.py`.

The generated entry file contains exactly:

```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]/"examples"))
from fpga.rounded_top import *
```

Staging overlays the experiment's FPGA Python modules onto the project source tree, writes the selected font binary to `fpga/font.bin`, changes `ROUNDED_VERSION` from 1 to 2, and applies `stage_vbi_commit.py`. That transformation selects `load_staged_rounded_scene`, adds synchronized retirement/copy windows, and extends frame bootstrap admission through row 1119. Compiling the editable top alone does not select the definitive staged-VBI design. Preserve the real live-flash, JTAG, MMCM and fault-reporter board modules; simulation substitutes are not physical firmware inputs.

The qualified invocation from `projects/raster-engine` was:

```sh
python3 -u experiments/amber-components/build.py firmware --rdc2 --staged-vbi --buffer-bram-inputs --seed 4 --output rounded_rdc2_staged_vbi_v1
```

Use a separate output directory when comparing with an existing build. The build directory contains `live-rounded.json`, `staged-vbi.json` and `buffer-bram-inputs.json` mode markers. These are synthesis-flow inputs, not merely decorative metadata.

### Pinned toolchain and elaboration

The recorded toolchain lock:

```toml
[pipelinec]
repo = "https://github.com/billiegoose/PipelineC.git"
rev = "b5a81c92f22ae613ffb1bfcad30db7410922f2c7"

[openxc7]
repo = "https://github.com/openXC7/toolchain-nix.git"
rev = "9ab9e2d7f549e6665ccd2a3a94f75f1dafacf29f"

[container]
nix_image = "docker.io/nixos/nix@sha256:7a007c766426c1877758ddc5cb87a965ac131fc78c582ce0083d922d51ae945c"
```

Nix dependency closure is additionally pinned by `tools/fpgatool/toolchain/flake.lock`. The actual build used the OpenXC7 nextpnr-xilinx compatibility executable and the generated chip database under `build/font-v2-timingdb`. Do not silently substitute a different device database, synthesis tool, placer or router. The reported available resource totals in the compatibility backend are not authoritative for the physical XC7A35T; the pack step checks the actual device resource ceilings and bitstream IDCODE.

PipelineC/Pypeline elaboration uses `--syn_tool open_tools --part xc7a35tcpg236-1 --comb --no_synth --pins boards/basys3/pins.xdc` (container-relative constraints path resolved by the script). `--comb` retains zero automatically added pipeline clocks in this flow; explicit registers and CDC synchronizers are part of the design. The driver stops after generating the final VHDL and synthesis inputs, before the normal integrated implementation. The custom mapping and routing phases below take over.

Per-build disposable compiler compatibility copies apply `pypeline-native-clock-wires.patch`, `pypeline-boolop-instance-names.patch`, and `pipelinec-timing-snapshot-memory.patch`. The copied compiler driver also removes the one-shot final-hook guard and intercepts final `top.sh` execution. Final board hooks must be applied to the actual final VHDL; do not modify the pinned checkout in place.

### Synthesis and memory mapping

Import the generated VHDL through the GHDL Yosys plugin. Run synthesis in two phases, using the commands recorded in `prepare_mapping.py`:

```text
synth_xilinx -flatten -abc9 -nosrl -arch xc7 -top top -run begin:map_memory
synth_xilinx -flatten -abc9 -nosrl -arch xc7 -top top -run map_memory:
```

Between phases, export the coarse netlist, pad the 11 selected logical memory banks onto ordinary BRAM data-lane widths, verify their logical projection, restore other RAM-style attributes, import the padded netlist, and preserve ASYNC_REG wires with `keep`. The padding implementation is derived from `tools/fpgatool/scripts/pad_bram_data_lanes.py` with read-only bank support. Do not infer that all RAMs should be padded or converted to block RAM.

After mapping, audit every RAMB18E1/RAMB36E1 pin: no live parity inputs, no live parity outputs except the explicitly qualified packed-font exception, no cascade inputs. Verify two separate RAMB18 entrant banks, one packed font BRAM, the two MMCMs and correct board-facing clock ports. Repair undefined FDSE D inputs only when proved irrelevant by CE=S and uninverted S; reject any other undefined register D input. Strip synthesis-only `$scopeinfo` records before passing the netlist to nextpnr.

The staging RAM maps to eight RAMB36E1 blocks without parity or cascades. The mapped resource totals before hold repair are 7,619 LUTs, 7,176 FFs, 20 RAMB36, 2 RAMB18, zero DSP.

### Hold-timing workaround (required part of the qualified recipe)

`--buffer-bram-inputs` invokes `tools/fpgatool/scripts/buffer_bram_inputs.py` on the mapped route-input JSON. This adds identity LUT1s (INIT binary `10`) to ordinary BRAM DIADI/DIBDI data pins directly driven by the Q output of a single FDRE/FDSE/FDCE/FDPE register. In the qualified run there were exactly 112 insertions. This adds routing delay, not an extra pipeline cycle. The unmodified JSON, repaired JSON and audit are all retained. Logical projection was verified; the pack step checks that every inserted identity LUT survives routing with the correct INIT and original type. Final audited LUT total is 7,731. Do not remove this workaround merely because functional simulation passes; verify routed hold and setup independently if changing it.

### Exact placement and routing

Seed **4**. No explicit `--placer` or `--router` override was supplied. The implementation relies on the pinned nextpnr-xilinx defaults, with the following exact invocation (working directory is the retained build's `pipelinec/top` inside the container):

```sh
nextpnr-xilinx --chipdb /workspace/build/font-v2-timingdb/xc7a35tcpg236.bin \
  --xdc /workspace/boards/basys3/pins.xdc --json fixed-route-input.json \
  --pre-pack ../clocks.py --seed 4 --timing-allow-fail \
  --report fixed-60-timing.json --detailed-timing-report \
  --write fixed-60-routed.json --fasm fixed-60.fasm
```

Algorithm evidence from the retained route log (not an assumption about modern nextpnr defaults):

```text
Info:     at initial placer iter 0, wirelen = 8377
Info:     at initial placer iter 1, wirelen = 7410
Info:     at initial placer iter 2, wirelen = 7289
Info:     at initial placer iter 3, wirelen = 7385
Info: Running main analytical placer, max placement attempts per cell = 43249650.
Info: HeAP Placer Time: 126.59s
Info: Running simulated annealing placer for refinement.
Info: Running router2...
Info: Running main router loop...
Info: Router2 time 116.68s
Info: Running router1 to check that route is legal...
Info: Router1 time 1.66s
```

Actual pre-pack clock constraints (`pipelinec/clocks.py`):

```python
ctx.addClock("clk_100p0", 100.0)
ctx.addClock("clk_74p25", 74.25)
ctx.addClock("clk_148p5", 148.5)
```

`--timing-allow-fail` is used to obtain reports, not to waive timing closure. The independent pack gate rejects any reported hold/min violation, any setup constraint miss, missing or incorrect pixel/renderer constraints, failed BRAM audits, failed identity-LUT projection, or resource use above physical XC7A35T limits. Required clocks: 148.5 MHz pixel, 74.25 MHz renderer, 12 MHz JTAG domains. Final reported Fmax: 154.249588 MHz pixel, 87.389671 MHz renderer, 456.829620 MHz JTAG DRCK and 887.311462 MHz JTAG UPDATE. Zero reported hold/min violations. A successful nextpnr exit alone is not qualification.

### Packing and hardware identity

The custom pack script checks equality of the A35T/A50T CPG236 package pin files and part YAML bodies after the first two lines, before using Project X-Ray `fasm2frames` and `xc7frames2bit` for the actual `xc7a35tcpg236-1` device. Assert the bitstream part-name header and configuration IDCODE write `0x0362D093`. The board-facing QSPI DQ1 pull-up constraint is significant; the generic elaboration script contains a legacy compatibility correction for final FASM, but that script stops before implementation in this split flow. Do not assume that the generic correction ran on this retained final FASM. Inspect the actual FASM and XDC when changing the backend.

### Input and output fingerprints

These SHA-256 fingerprints are from the retained artifacts of the physically qualified run. They are useful for determining which compilation phase diverges after infrastructure changes; they do not establish that a new run will be bit-identical.

| Repository-relative artifact | SHA-256 |
|---|---|
| `tools/fpgatool/build/raster-engine-source/rounded_rdc2_staged_vbi_v1/raster_rounded.py` | `9776542e4bdc7d00781ac4a1396517e6b2540b3344255d25ec8cb54de7b172e7` |
| `tools/fpgatool/build/raster-engine-source/rounded_rdc2_staged_vbi_v1/fpga/rounded_top.py` | `43d69ac0a7d14835205414e37787fa4e498140ba423411c73ca47047de5dd1f3` |
| `tools/fpgatool/build/raster-engine-source/rounded_rdc2_staged_vbi_v1/fpga/font.bin` | `5e3dc345ca95d66afc41e7dd3926359390842d6821d07fbedb11b7c09d7fd446` |
| `tools/fpgatool/boards/basys3/pins.xdc` | `2cbb7949f2982799d1e29f58fdbe91ddef41bfad3f762b6c1d3a6fa8f5c2f537` |
| `tools/fpgatool/build/font-v2-timingdb/xc7a35tcpg236.bin` | `dd034a9146c3721b5db2c9487566bf3dba36337282f15491974c3b1a8d8be937` |
| `tools/fpgatool/toolchain/flake.lock` | `daa9d4e8f602c760ba509015f7122fc2af1d6643775109c1ce2e22ba79c0eeeb` |
| `tools/fpgatool/build/basys3/rounded_rdc2_staged_vbi_v1/pipelinec/top/fixed-route-input-unbuffered.json` | `f0567747dda5fd29f9f5c4b5b2cb40d1051fdbd313f400bd544f9dd6f2b64210` |
| `tools/fpgatool/build/basys3/rounded_rdc2_staged_vbi_v1/pipelinec/top/fixed-route-input.json` | `8a0863af7c92aae97f3b05379ce83aceff45f77ce99304cd49ad2e9065a5175f` |
| `tools/fpgatool/build/basys3/rounded_rdc2_staged_vbi_v1/pipelinec/top/fixed-60-routed.json` | `e6759c29096c338a6818260909694c37dc9642fd57caf4841d3348a7af970757` |
| `tools/fpgatool/build/basys3/rounded_rdc2_staged_vbi_v1/pipelinec/top/fixed-60.fasm` | `94285cd0ab0743f3a5307f711136d2df40ba36927ab1b4f936725ef298a31898` |
| `tools/fpgatool/build/basys3/rounded_rdc2_staged_vbi_v1/raster-rounded-1080p60-basys3.bit` | `de4af5aec4acc95be1b27c010c3532db666c79c3bbbf102c78301ecc566fd1c2` |

## Primary build-tool reproduction and next milestone

The primary command `./fpga build --target raster-engine` at revision `7a4633d` reproduced the qualified design on 2026-11-30, using seed 4 and the audited BRAM input buffering profile. The unbuffered and buffered mapped netlists, routed netlist, FASM and configuration frames are byte-identical to the physically qualified checkpoint. The configuration payload SHA-256 is `7f1857070728f568a3d62c5223124c07410855f88ac28df5db1324094e89a258`; only the bitstream packaging timestamp differs. The original build path above is a historical reference. The reproduced configuration payload and recorded physical results satisfy the [FPGA storage policy](../../tools/fpgatool/docs/storage-retention.md), so the original generated outputs can be removed.

The current design loads and hot-replaces RDC2 scenes, but still embeds its RFV2 font at elaboration. After build-tool and source-layout consolidation, restore runtime RFV2 font loading and qualify replacement with the shared file arbiter and scene admission protocol. The target architecture treats both font and scene as independent replaceable data. Do not assume earlier standalone font-loader qualification proves combined raster-engine hot replacement.
