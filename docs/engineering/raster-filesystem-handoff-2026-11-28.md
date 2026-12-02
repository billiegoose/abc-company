# Raster Engine filesystem qualification — handoff

> Historical record recovered on 2026-12-01 from the task 1 verified archive and immutable stash. The original body below is preserved verbatim; original SHA-256: `10b50bead3cb43355d142312c1b97f99ef4e69b750c66d421c2ab2c0c4efbf14`. All resume instructions, board state, prior authorizations, current-source descriptions and artifact-retention assertions are historical, not current authorization or recovery instructions. The RDC2 and runtime RFV2 qualification records supersede this investigation. See `raster-runtime-assets-closeout-2026-12-01.md` for current evidence and retention limits.

November 28, 2026

## Objective

Restore live RDC1 rounded-scene uploads on Basys 3 at 1080p60. The original fully filesystem-backed renderer produced a magenta screen despite exact compiled HDL simulation. We are isolating each writable asset memory and its initialization path, qualifying each on physical hardware before combining them.

**Resume at Stage 5: production RDC1 decoder feeding only writable text descriptor RAM.** The isolated initializer is implemented and all five native tests pass. Integrated HDL and physical qualification remain outstanding.

## Repository and instructions

- Repository: `/Users/billie/code/billiegoose/abc-company`, branch `main`.
- Latest commit: `cac36ed` — Qualify flash-loaded curves and boot-populated text descriptors on Basys 3.
- Previous checkpoints: `792de4e` — Qualify boot-populated writable curve BRAM on Basys 3; `971b745` — Render the original Amber Components corner radii at 1080p60.
- No push requested or performed for the latest two commits.
- Numerous unrelated tracked and untracked changes exist, including moving geometry, editor integration, tooling and APPLEPIE. Never reset, clean or stage indiscriminately. Selectively commit qualified checkpoints.
- Read applicable AGENTS.md files. Preserve explicit ownership, registered timing, correctness by construction, conspicuous diagnostics and terminal first faults. Do not introduce silent retries or bypass timing gates.
- Basys 3 XC7A35T-1; Pypeline/PipelineC, OpenXC7, Yosys and nextpnr-xilinx. Pixel clock 148.5 MHz; renderer 74.25 MHz.
- Approximately 33 GiB disk space remained at last check. Preserve qualified artifacts and check space before large builds.

## A.P.P.L.E.P.I.E. — recommended for the new thread

Use A.P.P.L.E.P.I.E. proactively to inspect the physical board, particularly its seven-segment fault codes and LEDs. The application lives in `apps/applepie/`. Launch if necessary:

```sh
open apps/applepie/build/APPLEPIE.app
```

Inspect its documentation and available camera tooling. **Request fresh board-camera authorization early in the new thread. The user explicitly expects to authorize the new thread. Do not assume previous authorization transfers.** Only the board camera was authorized previously; monitor-camera access requires separate permission.

Use genuine camera captures only. An earlier assistant accidentally generated a fabricated board photograph and the user noticed. Never generate or reconstruct photographic evidence. If a capture is illegible, say so.

The user has authorized direct FPGA programming and debugging without needing to operate the compiler UI. Continue to ask the user to confirm actual monitor rendering after a timing-qualified image is programmed, unless monitor access is separately granted.

## Original failure

The full live firmware produced magenta after uploading `rounded-scene.bin`. An instrumented firmware reported deterministic fault `32AA`, meaning Y interpreter fault with row-writer ownership tag 0x2AA = 682. This tag is not necessarily the successor geometry row being constructed. The same design passed HDL comparisons of one and five consecutive full frames.

Physical QSPI readback of the existing 7,868-byte scene file matched the host export exactly:

- Observed flash address: `0x261300` (do not hardcode; use named filesystem object).
- SHA-256: `14966992a45ef2dd8eb7a8c32cb86d0af31d2384ea5a74b78d92088c4df705d1`.
- BLAKE2s-128: `a1babd464ebeeab34acc46827ddfd723`.
- No-write reload also failed. No evidence of file corruption.

Scene: 274 entering endpoints, 51 text descriptors, 367 codepoints, peak frontier eight. Around row 682, descriptors 34 (y679, x1198, layer6) and 42 (y671, x720, layer7) are active. No transition exactly at row 682. These are clues, not a proven root cause.

Refined Y/span diagnostics passed HDL but the attempted physical build failed hold timing. They have not been physically verified.

## Qualified checkpoints

All full-frame HDL passes compare all 2,073,600 RGB444 pixels exactly. Physical passes mean successful FPGA programming and user-confirmed correct monitor output, not physical pixel-by-pixel capture.

Stages 2–4 are independent experiments, not cumulative filesystem loading. Stage 4 returns curves to baked-in storage.

| Stage | Experiment | Status |
| --- | --- | --- |
| 1 | Original radii, all scene assets configuration-initialized | HDL + physical pass |
| 2 | Empty writable curve BRAM populated from baked reference | HDL + physical pass |
| 3 | Curve BRAM populated from flash, exhaustive readback | Native + HDL + physical pass |
| 4 | Empty nine-bank descriptor RAM populated from baked reference | Native + HDL + physical pass |
| 5 | Production RDC1 decoder populates descriptor RAM only | Five isolated native tests pass; integration pending |

All bitstreams below are under `tools/fpgatool/build/basys3/`, with filename `amber-components-scene-radii-1080p60-basys3.bit`.

### Stage 1

Directory: `amber_components_original_corners_1080p60`.
SHA-256: `a22cfccc26604166102516abd7c7ff2df31ecb86c2e691fbac22a9213139f804`.
4910 LUTs, 4369 FF, 10 RAMB36, 2 RAMB18. Original radii 1,2,4,5,6,7,8,11,13,15,17,18; 16 profile pairs; 359 geometry clocks per row.

### Stage 2

Directory: `amber_curve_boot_v3_seed1`.
SHA-256: `c9500c92a1a71da4818357a4c9a6c26e7f2ca9b731744d9e41c99780850583e7`.
5031 LUTs, 4397 FF, 10 RAMB36, 2 RAMB18. Zero-initialized 1024x2 RAMB18E1, two reads and one write, no parity or cascade dependencies. Setup limits 170.01/90.88 MHz, zero hold violations. Seed2 failed hold; seed1 passed.

### Stage 3

Directory: `amber_flash_curves_v2`.
SHA-256: `c0132c15681a5c5c50cbb4d01fd5d9c93b5d6c0044b85eb3f1c31fcbe988dcfe`.
5813 LUTs, 5104 FF, 10 RAMB36, 2 RAMB18. Setup limits 208.99/88.42 MHz, zero hold violations. Same zero-initialized curve BRAM mapping as Stage2. Three native loader and four readback verifier tests pass. Exact HDL frame. Physical fault display blank; user confirmed output.

Reads only curve section at offset 0x1500 using the physical file bus. Does NOT exercise the complete RDC1 parser. All 1024 destination words compared against independent baked reference before frame admission. Existing flash scene unchanged.

### Stage 4 — CURRENTLY PROGRAMMED BOARD

Directory: `amber_descriptor_boot_v5`.
SHA-256: `c668cc3d80553fc481078cbb0cf6ffaebbbecafa3fbceb12149de0020264a069`.
5217 LUTs, 4535 FF, 10 RAMB36, 2 RAMB18. Setup limits 170.44/83.65 MHz, zero hold violations.

All 64 descriptor slots written from baked ROM at runtime, then all 72 bits per slot read back and checked before admission. Two native tests pass, exact HDL frame. Coarse audit found nine zero-initialized 64x8 memories, one read and one write per bank; mapped destination 27 RAM64M primitives. Reference ROM remains distinct. No additional BRAM. User confirmed correct rendering including text and asked to commit and proceed.

Stage4 does not expose its descriptor verification status on the seven-segment display. Successful frame admission requires readback.

Qualified stage3 and stage4 are committed in `cac36ed`. Their detailed evidence is in `projects/raster-engine/experiments/amber-components/README.md`. Selective commit dependency audit found no missing local imports. HDL tests were performed in the working tree, not independently on a clean checkout of the commit.

## Stage 5 — implemented but uncommitted

`projects/raster-engine/fpga/demand_descriptor_boot.py` now has `make_descriptor_flash_boot(words)` in addition to the qualified boot-ROM initializer.

Hardware function signature:

```python
boot(write_address: uint6_t, write_data: uint72_t, write_enable: uint1_t,
     read_address: uint6_t, read_enable: uint1_t,
     complete: uint1_t, loader_error: uint1_t) -> descriptor_boot_t
```

Accept exactly 64 sequential writes with arbitrary gaps. Reject missing, duplicate, excessive, misordered or post-completion writes. After completion, independently read back all 64 slots, validating synchronous response validity, reference address and all 72 data bits. Admit rendering only after successful readback. Loader error is terminal.

IMPORTANT: the wrapper must validate the full decoder index before narrowing to six bits, preventing out-of-range address aliasing.

`fpga/test_geometry_memory.py` now contains `DescriptorFlashHardwareTests`, registered in `scripts/test.py`. Five tests pass (10.462 s): ordered external population including post-admission reads and extra-write rejection, missing final word, misordered word, corrupted high byte, loader failure. Uses randomized full-width 51 records plus 13 zero slots, with inter-record gaps.

Reproduce:

```sh
cd projects/raster-engine
python3 -u scripts/test.py --hardware --native-test fpga.test_geometry_memory.DescriptorFlashHardwareTests
```

Do not repeat implementation of these already completed changes. The actual loader integration remains undone.

## Next steps

Abbreviate `projects/raster-engine/experiments/amber-components/` as EXP.

1. Use the actual `fpga/rounded_assets.py::load_rounded_scene`, not a specialized descriptor-section reader. Exercise both preflight and copy passes of the complete production parser, with real QSPI file arbiter and named scene file. Tie reload/clear-error inactive, grant copying immediately (no frame admitted yet), and provide correct built-in font layout signature.
2. Route only descriptor writes into the verified destination. All other assets remain baked. Check full decoder index before narrowing, preserve all 72 data bits, check exactly 64 ordered writes and require successful loader completion followed by exhaustive readback. Do not weaken completion checks if timing differs.
3. Suggested minimal implementation: add a descriptor-source factory wrapping `make_descriptor_flash_boot`, reading the staged asset wire directly, and inject via existing `make_fixed_producer(..., descriptor_source=...)`. Keep ordinary static producer asset source disabled so curve and endpoint writes cannot become active. Reject any unexpected regular Y/span interface write. This is a proposed approach, not yet implemented.
4. Add isolated `--flash-descriptors` option to EXP/build.py. Require `--scene-radii`; exclude other boot/flash options and live firmware actions. Activate descriptor reporter, not curve reporter. Ensure staging includes `rounded_assets.py` and dependencies. `fpga/tool.py` has unrelated allowlist edits; preserve committed rounded_format/composition_cost entries.
5. Native integration test connecting actual loader through the existing native file arbiter fixture to descriptor initializer. Check ordered records including zero padding, no early admission, both file passes, successful readback and malformed-file rejection. Existing uncommitted `RoundedAssetHardwareTests` in `fpga/test_demand_assets.py` can provide a starting fixture.
6. Use the compiled RDC1 file and shared `file_mock.py` in HDL simulation. Replace only physical file transport and clocks, not the parser, destination or verifier. Require full-frame exactness.
7. Integrate shared seven-segment first-fault reporting for loader vs descriptor verification failure (e.g. 1003 for descriptor failure if available). Require memory audit, setup and zero hold, correct device ID and bitstream hash before programming. Verify genuine physical monitor output. Record evidence and selectively commit the qualified checkpoint.
8. Continue with other mutable asset memories individually, then combine qualified paths and test repeated reload/frame-lease behavior. Do not claim arbitrary compiler UI uploads are repaired yet.

## Relevant implementation files

- EXP/fpga/demand_capture.py: static top, boot_assets, boot_ready, boot_permit, descriptor/curve reporters, checkpoint selection.
- EXP/fpga/demand_fixed_banks.py: banked geometry and producer; injected descriptor sources already supported.
- fpga/demand_producer.py, fpga/demand_y.py: forward descriptor-source injection to private banked composition.
- fpga/demand_span.py: actual descriptor read requests and synchronous responses.
- fpga/demand_words.py: nine byte-lane `make_words72` memory implementation.
- fpga/demand_descriptor_boot.py: qualified baked-ROM boot and new external loader initializer.
- fpga/rounded_assets.py: production two-pass RDC1 loader, currently untracked other live-firmware work.
- fpga/demand_loader.py: byte decoder and record assembly.
- fpga/rounded_format.py: host compiler and format constants.
- EXP/fpga/rounded_top.py: full live top; reference for physical QSPI wiring, not target of isolated experiment.
- EXP/flash_curve_capture.py: existing physical/simulated file-bus staging pattern; inspect in full.
- EXP/file_mock.py: synchronous file-ROM substitute extracted into checkpoint commit.
- EXP/simulate_file.py: uncommitted full-live simulation helper.

Here fpga/ outside EXP refers to `projects/raster-engine/fpga/`.

## RDC1 format

| Offset | Data |
| --- | --- |
| 0x0000 | Nine LE32 header words: magic, viewport, reserved zero, counts, checksum, total length, font layout |
| 0x0100 | 64 RGB444 palette entries |
| 0x0200 | 512 entering endpoint slots, 56-bit keys in 64-bit records |
| 0x1200 | 64 nine-byte text descriptors |
| 0x1500 | 1024 two-bit curve deltas, one per byte |
| 0x1900 | Unicode scalars in 32-bit slots |

Unused storage zero. Checksum is payload-byte sum modulo 2^32 plus counts and font-layout word. Each profile pair occupies 64 bytes; pair zero is square. Solid endpoints carry four-bit pair index; text endpoints retain descriptor index.

Production loader opens the named file, validates a first pass, checks font-layout compatibility, waits for copy grant, resets parser and copies in second pass. All 64 descriptor slots including padding are emitted. The known 7868-byte file requires chunks 4096 and 3772, read twice. Readiness is published after copy completes.

## Pypeline pitfalls

- All-constant demand_load_t constructor may be folded into a Python object and rejected as non-int hardware value.
- `assets: demand_load_t = 0` passed elaboration but failed VHDL scalar-to-structure assignment. Avoid.
- Successful Stage4 fix: fully specified constructor containing a hardware-valued field. Static capture uses initialized one-bit ready register. Disabled producer asset source uses row-tag-derived index with every write strobe disabled.
- Every global Wire requires exactly one instantiated writer. Inactive reporter declarations can cause zero-instance writer errors. EXP/build.py specializes staged source to remove inactive reporters and wires. Extend correctly for new variant.
- Preserve registered response timing and validity. Missing response is a fault, not zero data.
- Memory audits reject inappropriate parity/cascade usage. Do not bypass them.
- Placement may pass setup and fail hold. Reroute identical mapped netlist with another seed rather than bypassing hold gate.

## Build and recovery

From repository root:

```sh
python3 projects/raster-engine/experiments/amber-components/build.py simulate --scene-radii --boot-descriptors --output amber_descriptor_boot_recheck
python3 projects/raster-engine/experiments/amber-components/build.py simulate --scene-radii --flash-curves --output amber_flash_curves_recheck

# Planned flags, not implemented yet:
python3 projects/raster-engine/experiments/amber-components/build.py simulate --scene-radii --flash-descriptors --output amber_flash_descriptors_v1
python3 projects/raster-engine/experiments/amber-components/build.py build --scene-radii --flash-descriptors --output amber_flash_descriptors_v1 --seed 1

# Restore currently qualified Stage4 image:
./fpga load tools/fpgatool/build/basys3/amber_descriptor_boot_v5/amber-components-scene-radii-1080p60-basys3.bit --board basys3

# Restore Stage3 image:
./fpga load tools/fpgatool/build/basys3/amber_flash_curves_v2/amber-components-scene-radii-1080p60-basys3.bit --board basys3
```

Use unique build names. Build logs: elaborate.log, map.log, route.log, pack.log. Audit `pipelinec/top/fixed-coarse.json`, `fixed-route-input.json`, `fixed-pin-audit.json`, `fixed-60-timing.json`. HDL failure logs: `tools/fpgatool/.fpgatool/cache/hdl-sim/<hash>/build.log` (outer exception gives exact location); also verilator.log and make.log if present.

If only routing fails, preserve mapped netlist, reroute fresh seed in separate directory using generated route.sh and pack.sh, same corrected font-v2 timing DB, clock and pin constraints. Copy required marker JSON, clocks, route input and pin audit. Require pack checks. FPGA loads are volatile SRAM, not flash writes.

## Fault reporting

Shared reporter came from thread `t3-thread://v2/a04b34df-91f8-4044-8cca-ed382e1b1441/4d2a9d65-f67e-4933-a4d3-34494c237039`.

Shared files in tools/fpgatool/examples/hardware: fault_reporter.py, seven_segment_glyphs.py, seven_segment_scan.py. Board binding: examples/fpgatool_board/basys3/seven_segment_display.py.

Sticky first-fault codes in live design: 1000 loader rejection, 2rrr endpoint/frontier, 3rrr Y, 4rrr X, 5rrr scheduling/upload, 6rrr row packet writer, 7000 deadline, 8000 FIFO. Refined Y/span codes 9 missing/stale endpoint response, A ordering/bounds, B unbalanced coverage, C invalid ownership transition, D missing descriptor response, E invalid text coordinates, F span queue/completion invariant. Check actual source before assigning new codes.

Cross sticky pixel-domain fault bits separately through synchronizers; do not transfer unsynchronized multi-bit codes. First-fault order across domains is observation order, not exact chronology.

## Suggested prompt for fresh context

Read this handoff and the repository instructions. Continue Stage5 from the existing uncommitted descriptor flash initializer and five passing native tests. Wire the real production RDC1 decoder to only the nine descriptor banks, retain exhaustive reference readback, add an isolated build option and qualify native integration, compiled HDL, mapping, timing and physical rendering. Preserve all qualified checkpoints and unrelated worktree changes. The board currently runs the working Stage4 image. Use A.P.P.L.E.P.I.E. proactively and request fresh board-camera authorization at the start of this thread; the user expects to authorize it. Use genuine board captures only. Commit qualified checkpoints selectively; do not push without request.

## Revised qualification sequence — isolate hot reload

The operator suspects the original physical 32AA fault may originate in hot reloading rather than filesystem memory initialization. This is a hypothesis, not a diagnosed root cause.

Stage 5 is physically qualified and committed as ddaf4c4. Stage 6 has passed seven isolated native tests, two production-loader integration tests, exact full-frame HDL comparison, memory mapping and seed-2 physical timing. Seed 1 failed pixel setup in existing scanout control; the unchanged mapped netlist passed seed 2 at 176.83/79.80 MHz with zero reported hold violations. Stage 6 is programmed into volatile SRAM; board fault display is blank, monitor confirmation outstanding.

Remaining gates:

6. Confirm Stage 6 monitor rendering and commit.
7. Independently qualify filesystem-populated palette memory.
8. Independently qualify filesystem-populated entrant endpoints.
9. Combine all qualified asset destinations in a cold-load-only renderer. No hot reload machinery.
10. Exercise the actual production frame lease: stop, drain and restart repeatedly without any asset RAM writes. Check ownership, pending requests and responses, producer state, FIFO state, frame boundaries, and first-fault diagnostics. Sweep request phases, including requests during active rendering.
11. Reload identical file contents repeatedly using the qualified lease. Verify no writes during renderer ownership and no premature publication.
12. Alternate genuinely different valid scenes, including differing counts and text, and verify every admitted frame against its scene reference.

Keep each gate independently reproducible. Require native, compiled HDL, memory mapping, timing, and physical qualification as applicable before committing. Preserve the last known-good volatile bitstream and unrelated worktree changes. No timing bypasses or silent recovery.

Stage 6 physical monitor confirmed correct by operator. Qualified checkpoint committed as `8c22cd3`. Stage 7 native controller tests (9/9), full-frame HDL and physical mapping/timing passed; physical display qualification next.

Stage 7 physically confirmed correct by operator and committed as `c89fe8c`. Board currently runs qualified Stage 7 seed-2 bitstream. Stage 8 isolated entrant RAM controller passed all eight native tests; frontier integration and physical qualification remain.

Stage 8 initial HDL capture was completely black because the experimental entrant initializer incorrectly expected 274 logical writes instead of 512 physical RDC1 writes. Corrected the contract to require all 512 ordered slots, including zero padding, independently checking the published logical count. Eleven isolated tests and two production-loader integration tests now pass. Full compiled HDL frame matches all 2,073,600 pixels (amber_flash_entrants_v2_sim). Physical mapping and timing remain outstanding. This experiment does not establish the original production fault cause.

Stage 8 physical seed 1 passes 157.58/86.98 MHz with zero hold violations, data-lane and MMCM audits. 512x56 destination is all-zero initialized, mapped to RAMB36E1; reference occupies one additional RAMB36E1. Volatile programming succeeded; dark board capture shows no illuminated fault code. Monitor confirmation pending; selective Stage 8 index preserved.

Stage 9A combines the five independent readback controllers and a single production RDC1 loader. Explicitly suppress non-curve write strobes on the producer curve input to prevent competing descriptor writes. Full compiled HDL frame matched all 2,073,600 pixels on first attempt (amber_flash_all_v1_sim). Physical qualification next. Stage 9B will separately exercise the production writable topology without revocable leases or reload.

**Stage 8 physical qualification FAILED.** Operator reports completely black monitor and seven-segment fault 1006 (entrant verifier). Native and compiled HDL tests, mapping and routed timing had passed. Do not commit Stage 8 or program Stage 9. Stage 9A compiled HDL passed, but routing seeds 1–5 failed either setup or hold; suspend it pending Stage 8 root cause. Preserve the failing Stage 8 bitstream and staged source. Next isolate the verifier first-fault branch, address and data; no flash mutations or silent retries.

Stage 8 diagnostic v1 reproduced the physical fault as 7000: readback data mismatch at entrant address 0, after successful write-count and response-tag checks. Different physical BRAM placements reproduced the failure. Diagnostic v2 compares the captured first write, actual RAM readback and reference ROM readback independently with literal entrant zero (0x02d05202498cbe). Fault 7Axx flags: 01 destination mismatch, 02 reference mismatch, 04 write mismatch, 08 destination zero, 10 reference zero. All 18 native tests, full HDL frame, data-lane audit and physical setup/hold gates pass. Awaiting physical diagnostic result.

Diagnostic v2 physically reports 7A01: destination RAM returned incorrect nonzero data at address 0; captured first write and independent reference ROM both match literal 0x02d05202498cbe. This isolates the failure to the writable entrant memory path or its implementation. Investigate a standalone 512x56 single-port physical BRAM qualification without flash or rendering, preserving the same late padding/mapping rules. Do not treat the Stage 8 checkpoint as qualified.

Standalone entrant BRAM probe v1 reproduced B000 on the physical Basys 3: data mismatch at address zero on the first pass. No filesystem, raster, VGA, MMCM, or CDC participates. The single 512x56 RAM maps through identical late padding to a RAMB36E1 in 72-bit SDP READ_FIRST mode with seven active byte enables. Native board clock 100 MHz, routed Fmax 145.4969 MHz, zero hold violations. Bitstream SHA-256 b6c4c6028c6ce793ba811876fd6aabd54e67e4d1b70525b701b20d1a28c3da87. This is an isolated physical reproducer; exact implementation defect remains unknown. Preserve original probe and artifacts. Next compare narrower banks and capture the first incorrect byte.

Standalone split-bank control physically passed (operator confirmed 600D). Two RAMB18 primitives implement the same 512x56 logical memory using 32+24-bit banks, with identical one-clock latency and no parity payload or cascades. 204 LUTs, 94 FF, 134.916 MHz Fmax at 100 MHz, zero hold violations. Bitstream SHA-256 e2c73ade775dde2178048b51679e23392b7fb7ef9ec92b486a1c3eee9e7d3a85. Wide writable SDP implementation remains unqualified.

Physical split-bank success independently captured: 600D, SHA-256 1af501443141485777972b6d68937344db115951736564a457321417eaaa485e. Wide SDP byte diagnostic subsequently displayed E0AA: first mismatched byte is byte 0, observed AA, expected BE at address 0 if the first record failed as in the previous wide probe. XOR 14. Capture SHA-256 c623ccca8b3d6637ac78a440a561610fc550f7636fdd8a73ccdb46abbbb13db1. Standalone failure excludes flash, scene loading, rasterization, MMCMs and CDC from the reproducer. Exact physical defect remains unproven. Next qualify split-bank entrant destination in Stage 8 before resuming Stage 9.

The split entrant integration passes 19 native tests and exact full-frame HDL comparison. Physical mapping contains zero-initialized 512x32 and 512x24 destination banks, each mapped to one RAMB18E1 SDP x36, with no parity payload or cascades. Integrated physical qualification is blocked by timing. Identical netlist SHA-256 ad096498a31c96f5324b386759eb3fecece2a9689ff223d8b4666f55e96dfeeb: seeds 1 and 2 meet setup but fail hold; seed 3 fails both; seed 4 passes hold but fails renderer setup; seed 5 reports hold violations and was interrupted during the bounded sweep. No unqualified image has been programmed. Investigate the recurring short BRAM-input paths and router minimum-delay optimization before further seed attempts. Stage 9 remains suspended.

### Stage 8 split-entrant routing investigation

All five identical-netlist routes completed (SHA-256 `ad096498a31c96f5324b386759eb3fecece2a9689ff223d8b4666f55e96dfeeb`). Seeds 1, 2 and 5 meet setup but fail hold; seed 3 fails both; seed 4 is hold-clean but achieves only 72.39557 MHz renderer. No integrated split-entrant bitstream has been qualified or programmed. The pinned OpenXC7 nextpnr revision is `93b4a52731d006e1504fd6a455a5d820820e080f`; source inspection confirms experimental timing-driven ripup in both routers uses `get_setup_slack`, not hold slack. Alternative routing optimization is a controlled experiment, not a guaranteed hold repair. Preserve all timing gates and the physically proven standalone split-bank topology.

### Stage 8 — physically qualified, November 29, 2026
Seed 4 with --tmg-ripup closed timing on the identical split-entrant netlist: pixel 182.748535 MHz, renderer 75.551529 MHz, zero hold violations. 6815 LUTs, 6459 FF, 10 RAMB36, 4 RAMB18. Bitstream: tools/fpgatool/build/basys3/amber_flash_entrants_split_v1_seed4_ripup/amber-components-scene-radii-1080p60-basys3.bit. SHA-256 6999d9de7c24b2ce5a1189f7b80bc7f8cc241388648e55656c7b5ece7b8edc9b. Successfully programmed volatile SRAM. Board fault display blank; operator confirmed correct monitor rendering. Native tests 19/19; compiled HDL exact across all 2,073,600 pixels. All five filesystem-backed asset memories are now independently qualified. Preserve this working bitstream as the recovery checkpoint. Hardware ECC remains a separate investigation; the original production 32AA fault has not yet been conclusively explained.

Stage 8 committed as `61ff57f`. Standalone BRAM reproducers and qualification evidence are retained in projects/raster-engine/experiments/entrant-bram-probe/. ECC configuration bits and physical signal metadata exist in the pinned toolchain; ECC remains an independent, unqualified investigation. Resume Stage 9 combined cold loading with the qualified split entrant RAM. Prioritize restoring live scene uploads.

Stage 9A combined cold loading with the qualified split entrant topology passes compiled HDL simulation: amber_flash_all_split_v1_sim, all 2,073,600 RGB444 pixels exact. Production runtime entrant memory still requires the split topology. Next qualify combined cold loading physically, then exercise the production ownership lease independently of asset mutation.

Stage 9B production split entrant adapter implemented behind the original single-port read-first interface, without an additional pipeline stage or baked reference. Three full memory rewrites and 1024 randomized transactions match the original logical RAM interface. All 20 entrant native tests pass. Actual rounded_top production cold-load HDL (rounded_production_split_cold_v1_sim) matches all 2,073,600 RGB444 pixels; simulation substitutes file transport and clocks and disables reload. Physical qualification remains outstanding. Stage 9A mapped netlist SHA-256 747411e75aabd7ea9a57b5feadf113bb31fb6f5dbec802e1896d08a631e1a614, 7388 LUTs, 6846 FF, 12 RAMB36, 6 RAMB18; pin audit passes. Ordinary seed 4 setup passes but hold fails. Do not program that route.

Stage 9A timing closed using an audited post-map insertion of 102 identity LUT1 cells (INIT=2'b10) on directly registered BRAM data inputs. Targeted two-LUT repair merely moved hold violations to other inputs; systematic buffering passed on seed 2. Exact reverse projection recovers original netlist SHA-256 747411e75aabd7ea9a57b5feadf113bb31fb6f5dbec802e1896d08a631e1a614. Repaired netlist SHA-256 45d0aaf5aa4f01738f04227efc04e0f047d8228ae23d44df9b8068dc8cefde51. All 102 identity LUTs retained after routing. 7490 LUT, 6846 FF, 12 RAMB36, 6 RAMB18. Fmax 150.8068/90.4404 MHz, zero hold violations. Bitstream amber_flash_all_split_v1_hold_all/amber-components-scene-radii-1080p60-basys3.bit, SHA-256 b29edd174cbb23c44a5a6e95ed1b1d4d7c2dff27f4f8a795047f4c9d1db0f5ce. Correct XC7A35T IDCODE. Await physical display verification before qualifying. Retain and generalize the hold repair as an auditable toolchain pass after physical validation.

Stage 9A PHYSICAL PASS, November 29, 16:05 EST. User confirms correct monitor output after programming b29edd174cbb23c44a5a6e95ed1b1d4d7c2dff27f4f8a795047f4c9d1db0f5ce. Board-camera authorization expired; independent seven-segment observation unavailable. All five filesystem-backed memories operate together. Preserve this checkpoint. Next generalize the audited BRAM input hold repair and qualify production cold-only firmware.

Stage 9A committed as 51d380e. Stage 9B cold-only production build mapped exactly two entrant RAMB18 SDP x36 primitives, with 32- and 24-bit logical payloads and shared write enables. Corrected the audit to recognize the split banks under the logical entrant parent hierarchy. Production mapping: 6676 LUTs before buffering, 6670 FFs, 11 RAMB36, 3 RAMB18. Reusable hold repair inserted 102 identity LUTs with exact projection verified. Seed 2: zero hold violations, renderer 87.0474 MHz, pixel 146.0280 MHz (setup fails), both JTAG clocks pass. Do not program. Next route identical buffered netlist with alternate seed.

Stage 9B buffered production cold-only firmware closes timing on seed 4. Buffered netlist SHA-256 172bf47607544cf407f5e986fdd9cc7f4167e6f2f5eb67ce5faf1ef48adc686a. Resources: 6778 LUTs, 6670 FFs, 11 RAMB36, 3 RAMB18. Pixel Fmax 184.2978 MHz, renderer 93.6067 MHz; both JTAG clocks pass, zero hold violations. Packed bitstream rounded_production_split_cold_v1_seed4/raster-rounded-1080p60-basys3.bit, SHA-256 1c23c1bf805f0a8a98e184ada063082ff66e8ee6edb9ff43adfb9b4c95f388f8. Loader reload and clear-error inputs are tied inactive. Await physical monitor confirmation before qualification and commit. Next Stage 10: exercise real frame lease withdrawal, natural drain and reacquisition without any asset writes.

Stage 9B PHYSICAL PASS, November 29, 18:01 EST. Operator confirms correct monitor output. Board camera capture SHA-256 6435b42371d5bf57efc445f7f5b33f2471aeadc6b2e3de05c3e0b4e71a01938a shows blank fault display. Qualified production cold-only bitstream SHA-256 1c23c1bf805f0a8a98e184ada063082ff66e8ee6edb9ff43adfb9b4c95f388f8 remains programmed. Stage 10 must exercise the production lease with immutable assets, no reload or copy strobes after boot, natural frame drain, repeated restart and exact frame verification. Preserve Stage 9B artifacts and unrelated work.

Stage 10 compiled HDL PASS. Generated top.v SHA-256 d9a6682ddce1cc0eeedbad615015dc35f40f1bb5c697fb5ebe839451da376225; final driver SHA-256 6168e1de9a5d1e804a0684da4b74038d88d09063aea3b61f5a658d41af3a37bf. Four withdrawals at (32,0), (1000,341), (1000,682), (1919,1079). Four acknowledged releases and grants; 10 exact admitted frames, nine fully black unadmitted frames; 39,398,400 active pixels checked; zero post-boot asset strobes or faults. Initial driver failures were independently established test harness problems: flattened bus output identifiers, active-low VGA polarity, final-pixel completion counting. No change to generated HDL for the latter two corrections. Stage 10 physical qualification next. The original 32AA root cause remains unproven.

Stage 10 PHYSICAL PASS, November 29, 2026. Six native scanout/lease/probe tests passed. Autonomous sixteen-cycle diagnostic firmware, seed 4 with 102 BRAM input identity buffers: 6900 LUTs, 6714 FFs, 11 RAMB36, 3 RAMB18; setup 210.3049/79.2519 MHz, both JTAG constraints passed, zero hold violations. Bitstream tools/fpgatool/build/basys3/rounded_production_lease_probe_v2/raster-rounded-1080p60-basys3.bit SHA-256 0e12c414dfb4028ee6dc1c9977a5f16901346bc882c2d9056ea7cb20fec99f52. Volatile load succeeded. Board camera SHA-256 93a1ff9eee26461ecacb11a122792b451b41157d073e4b85a1494ea7fc75cd04: LD15 pass on, LD14 fail off, seven-segment blank. Operator confirmed correct final scene, then manually reprogrammed and visually confirmed repeated scene/black alternation. Proceed to Stage 11: actual production reload with identical rendered content, requiring genuine writes to all five memories and no digest-based no-op. Original fault root cause remains unproven.

Stage 11 compiled HDL PASS on first attempt. Original scene A: 7868 bytes, SHA-256 14966992a45ef2dd8eb7a8c32cb86d0af31d2384ea5a74b78d92088c4df705d1, BLAKE2s-128 a1babd464ebeeab34acc46827ddfd723. Equivalent scene B: SHA-256 65db42e978c5eb3c263c0e68dafbb97c14ed8580b1ed4dff1af47b43ac42d446, BLAKE2s-128 6e16f8c908c9913c09337e72e221ad02. Only invisible palette entry 63 and checksum differ. Unchanged digest control: zero writes and zero ownership releases. Four genuine replacement trials, each 2031 ordered address/data-verified writes to all five memories and exactly one ownership release/reacquisition. Including boot, 10155 verified writes. 18 exact admitted frames, five black frames, 47692800 active pixels checked. No faults or writes while ownership held. Production loader, lease and renderer unchanged. Physical flash/JTAG transport is not covered by this HDL file-ROM fixture. Next qualify actual JTAG replacement on hardware.

Stage 11 PHYSICAL PASS. Full uninstrumented live production firmware, seed 4, 102 audited BRAM input buffers; 6741 LUTs, 6670 FFs, 11 RAMB36, 3 RAMB18; setup 180.1153/89.5015 MHz, both JTAG clocks passed, zero hold violations. Bitstream tools/fpgatool/build/basys3/rounded_production_live_v1/raster-rounded-1080p60-basys3.bit SHA-256 2a38d05dedbf7a7c66688025d5ae3e73a4f645cd88c521af605602cfc6e45d71. Four actual named-file commits A→B→A→B→A, all reloads acknowledged, no resets. Original A restored. Final board camera SHA-256 0d3a9b1bfda06e39698ea4847ad12a3f354bc7022a5ac118b110762dd5c9e0d9 showed blank fault display; operator confirmed correct visible scene. Stage 12 requested: visibly distinct scenes, automatic boot cycling and manual debounced pushbutton switching, using make_button. Preserve the qualified production firmware unchanged.

Stage 12 software qualification PASS. Alternate teal scene B: 6612 bytes, 14 entering endpoints, three text descriptors, 53 codepoints; SHA-256 67cd111160d4f00e08978c58f248bd8ba837fe573aa65588b9116c406effe4bc, BLAKE2s-128 9c32e34cc03078e8acc3c9e8815cad7e. Independent pixel references for A and B. Distinct-cycle compiled HDL test passed first attempt: unchanged-digest control and four actual replacements, B loads 1717 ordered writes, A loads 2031 ordered writes. Total 9527 writes including boot, 18 exact admitted frames and five black frames, 47692800 verified active pixels, zero faults. Nine native moving-scanout tests pass, including automatic/manual scene switch controller, ownership fault detection and make_button contact-bounce/hold checks. Physical named-file selection and controller integration remain outstanding.

Stage 12 PHYSICAL PASS. Alternate file installed as rounded-alternate.bin at 0x265100, digest 9c32e34cc03078e8acc3c9e8815cad7e. Diagnostic firmware rounded_production_switch_probe_v1, SHA-256 7d87605b1e6b77764b35c94f4c699ae2bb14ce1706fcfb8556f6da201a4833ee. Seed 4, 6923 LUTs, 6688 FFs, 11 RAMB36, 3 RAMB18, 102 identity buffers, setup 167.1682/76.4584 MHz, zero hold violations. Automatic completion board camera SHA-256 bfdd8c83c114e5deda079aad4e5666660ff1ea469588471b0e12728ec672e8a1: LD15 on, LD14 off, LD13 off, LD12–10 on, fault display blank. Operator enthusiastically confirmed manual switching works. Next Stage 13: restore Stage 11 normal live-upload firmware and qualify raster-engine GUI end to end. Do not use diagnostic switch firmware for GUI uploads.

Stage 12 committed as fba3082. Normal Stage 11 live-upload firmware restored to volatile SRAM, verified SHA-256 2a38d05dedbf7a7c66688025d5ae3e73a4f645cd88c521af605602cfc6e45d71. Board camera SHA-256 bc17ad11176782d4c22aae5570a5eb989076e9726c6a1a1cfd6d2c0f0c8af5e6 confirms blank fault display. Stage 13 GUI qualification initiated; preserve existing editor worktree changes.

Stage 13 PHYSICAL PASS. All 27 targeted GUI/API tests passed. Running Raster Engine HTTP export produced the exact qualified 7868-byte Amber Components RDC1 file, SHA-256 14966992a45ef2dd8eb7a8c32cb86d0af31d2384ea5a74b78d92088c4df705d1. Operator confirmed successful live GUI upload and correct physical rendering using the qualified Stage 11 production firmware. Next: consolidate the GUI and upload API around the demand-driven rounded-corner renderer, removing the legacy FPGA engine selector and legacy upload format support.
