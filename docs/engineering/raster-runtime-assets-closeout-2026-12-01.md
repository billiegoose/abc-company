# Runtime scene and font qualification — closeout

Date: 2026-12-01. Yardmaster task 2. Basys 3, XC7A35T, 1920×1080 at 60 Hz. **Status: PASS — canonical production firmware qualified for independent, seamless runtime RDC2 scene and layout-compatible RFV2 font replacement in exact HDL and on Basys 3.** This record separates retained physical observations, exact HDL results, and new read-only verification. The final section records the new operator-authorized physical pass.

## Source and maintained target

Reviewed commits `5174e177f8c79b222e994073fa209e94c814b818` (cold RFV2), `6190ab6b773af40072fe5bacadae55a235e2bb55` (layout-compatible hot RFV2) and `0d9643c9c13eccadf5b86f5b7f268a724fb7df24` (consolidation). The sole maintained command is `./fpga build --target raster-engine`. `tools/fpgatool/targets.py` selects Basys 3, placement seed 4 and audited BRAM input buffering; `projects/raster-engine/scripts/prepare_raster_engine.py` stages the directly maintained firmware overlay, with RDC2, staged VBI and hot runtime font markers. There is no embedded scene or font content. The intermediate cold/hot build target names are retired. Six target-dispatch regression tests passed again in this task.

The canonical top, SHA-256 `f2fdd570e9e931c31d54e9025ddc93e525557e8b48b60e1466f321dc22205260`, matches the retained consolidated staged top byte for byte. A conservative static AST traversal of local `fpga.*` imports identified 51 modules including the top; all match the tracked common/overlay sources. The 50 supporting modules also match the retained successful hot-font cold-start and reload HDL source directories. Their simulation tops replace physical clocks and file transport and add instrumentation; the successful simulation tops contain the final actual RAM response-valid/address checks. The earlier intermediate `runtime_font_hot_source_1796073451` top differs in those checks and is not the final successful source. Extra unrelated staged experimental files are not in the static local import closure. This is a source comparison, not a fresh synthesis from a clean checkout or a proof of arbitrary dynamic imports.

## Definitive bitstreams and artifact identity

All paths in the following table are relative to the shared checkout `/Users/billie/code/billiegoose/abc-company/tools/fpgatool/build/basys3/`. Each directory contains `raster-rounded-1080p60-basys3.bit`. All four full-file hashes were independently verified again during closeout. Retain the entire identified qualification attempt/source directories, not just the bitstreams.

| Checkpoint directory | Full bitstream SHA-256 | Physical scope |
| --- | --- | --- |
| `rounded_rdc2_staged_vbi_v1` | `de4af5aec4acc95be1b27c010c3532db666c79c3bbbf102c78301ecc566fd1c2` | Embedded-font seamless scene replacement |
| `runtime_font_cold_seed1_1796071141` | `87c21590dcdca65b1cf0bc3de6ce86e19afc11aa00b7ceaf8d2bfd4e1973ab40` | Runtime cold font and scene loading, actual scene replacement |
| `runtime_font_hot_seed4_1796077707` | `fe7ffd97a150e25850027291e5ac90970ae3ea44c2d4757274da50c413225a4f` | Actual font replacement and restoration without FPGA reset |
| `raster_engine_20261130_234213_8a5aff77` | `e1169b1b8af2c5043f336c51baf77381eaaf78f7ed97074381bebe7db0fff687` | Configuration-equivalent rebuild; no distinct physical programming observation recorded |

The final two attempts have identical SHA-256 values for the following `pipelinec/top/` artifacts:

| Artifact | SHA-256 |
| --- | --- |
| `fixed-route-input-unbuffered.json` | `277e66ee3918e252d7e82351094cd2d4f81b9cb71e78bb211ede89ccb0d929b4` |
| `fixed-route-input.json` | `e0213f3c36422e3677907bbc0decbe47f2d17dd9c737630522c6513fa79f1e8d` |
| `fixed-60-routed.json` | `1c38d3597327d2e7275d8f549c07677badb08aa474c5417c5818f89bc505a1de` |
| `fixed-60-timing.json` | `2de3270ce0b9091d330f2b6c296b1567e9a275d2ba3ba53dca44b7bf8992eb3d` |
| `fixed-pin-audit.json` | `c9f03bd6498f7533676b4c20aed78396410fd650bb657aef07703718f5d20eda` |
| `fixed-60.fasm` | `0b273d91671b7bb88dd694dc848063c1c01b6db89fc2089183bcd6aad4f282d7` |
| `fixed-60.frames` | `b1c9bbeb60c0a7fa706e3d7d5355949b4f80957276ff1266d4f3cdefdfc4b425` |

Both `.bit` headers specify `xc7a35tcpg236-1`; the recorded pack logs verify XC7A35T IDCODE `0x0362D093`. Both files are 2,192,118 bytes. Parsing the Xilinx tagged header yields identical 2,192,012-byte `e` data fields, SHA-256 `7d67121eb9775cd49d78f152e650e454bd6d5a5ac39d783a12132c49488e4561`. The earlier agent's handoff used a different payload boundary: bytes from the `AA995566` synchronization word (offset 154) through EOF, SHA-256 `3ebe78d464d2bee92c7a658eb55d7eafdef1f7455efbe4187265898476657dec`. This is not a configuration mismatch. Retained header inspection shows differing date/time fields. Physical observations remain attributed to the exact originally programmed file, not falsely attributed to the separately packaged rebuild.

### Routed acceptance

| Checkpoint | Pixel MHz (required 148.5) | Renderer MHz (required 74.25) | Hold violations | LUT | FF | RAMB36 | RAMB18 | DSP |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Staged RDC2 | 154.249588 | 87.389671 | 0 | 7731 | 7176 | 20 | 2 | 0 |
| Cold RFV2 | 178.412125 | 80.398781 | 0 | 9014 | 8682 | 20 | 2 | 0 |
| Hot RFV2 and canonical rebuild | 183.722214 | 84.580902 | 0 | 9127 | 8931 | 21 | 2 | 0 |

The retained mapping/packing logs and routed timing reports were examined for all four checkpoints; pin audits and setup results agree with the records. Both JTAG domains also pass their 12 MHz constraints. The cold route-input fingerprint is `fb8b27ecd7b5bb5a66be486479c974b65f81b53b68e75a45a8fd3f925400056b`; the canonical pin audit reports `verified_data_lanes: true`, including the qualified packed-font data-lane exceptions and 112 identity hold-repair LUTs. No new routing, mapping or board operation was performed.

## Evidence matrix

The historical test and physical results below are scoped to their source/checkpoint; they are not newly executed tests.

| Capability | Native / exact HDL | Physical observation | Status on consolidated architecture |
| --- | --- | --- | --- |
| Cold load scene and RFV2 | Two runtime-font tests at `5174e17` cover initial loading, relocated/modified font, rejection and no-op; cold HDL at both cold and hot checkpoints reports all 2,073,600 pixels exact | Cold-only checkpoint showed Breakout on startup, then Amber Components after user upload. Hot-font checkpoint displayed correct baseline text before its font trial and normal text after restoration | Cold-load HDL covered by final hot architecture; previous physical observations retained |
| Distinct RDC2 hot replacement | 13 historical decoder/loader/staging tests; ordinary and maximum-sized staged-VBI HDL each check four replacements, 22 exact admitted frames, 47,692,800 pixels and no replacement black frame | User confirmed seamless live upload with staged-VBI embedded-font firmware; later cold-runtime checkpoint accepted actual scene upload | Final two-font-BRAM scene-specific HDL passed December 1 (four replacements, 47,692,800 pixels, no replacement black frame, zero post-boot font writes); physical scene change and restoration passed December 1 with no visible interruption reported |
| Independent layout-compatible RFV2 hot replacement | Four isolated publication-controller tests; final hot HDL checks 3,072 ordered packed writes including boot, 3 publications, 17 exact admitted frames, 2 startup black frames, 39,398,400 pixels; no-op controls cause no writes or lease cycles; unchanged scene memories not rewritten | User confirmed vertical-striped text and subsequent restored normal text on physically programmed hot-font checkpoint; both reloads acknowledged without reset | Exact final-architecture HDL and visible artwork changes established. The original trial lacked explicit no-blink confirmation; the December 1 canonical physical trial subsequently confirmed seamless font change and restoration. Pixel-exact continuity remains HDL evidence. |

Original records: [staged VBI](raster-staged-vbi-qualification-2026-11-30.md), [cold RFV2](raster-runtime-font-qualification-2026-11-30.md), [hot RFV2](raster-hot-font-qualification-2026-11-30.md). The original [Qualify Filesystem-Backed Memories thread](https://app.t3.codes/threads/a04b34df-91f8-4044-8cca-ed382e1b1441/586302cf-0c34-413e-afde-07b65e94ed6b) was read with `t3 thread show`. Direct human replies confirm Breakout/Amber, vertical stripes, and restored normal text. The previous agent's last confirmed hardware state was hot-font checkpoint with original font restored; current board/flash state has not been independently checked. Do not infer a new authorization or current state from that thread.

### Retained HDL and input evidence

Retain these attempt directories in the shared `build/basys3/` and their associated staging directories under `build/raster-engine-source/`. The logs were read again; both cold PNG captures and reference frames remain present. Pillow was unavailable in the host interpreter, so this pass did not repeat the PNG pixel comparison. Physical flash transport and the real arbiter were substituted in runtime HDL tests; exact pixels do not establish physical QSPI behavior. The maximum-scene test stresses file/replay capacity, not worst-case composition.

| Evidence directory | Key artifact | SHA-256 |
| --- | --- | --- |
| `rounded_rdc2_staged_vbi_v1_sim_sim` | `reload-cycle.log` | `baa223f9a6dddb2ff5aa40c2e1add6d03cd7fe5e374e027df187c56f551ffcb7` |
| `rounded_rdc2_staged_vbi_max_v2_sim` | `reload-cycle.log` | `a2a73e319be59d0626ae2538304bc7ac9dcf9bc7b087d362bf0b06d839d5e0da` |
| `runtime_font_cold_hdl_1796068104` | `verified-frame.png` | `c744bc88014571df5adb02598fa5b68a6846c75989e05ce625ec241fedda07bc` |
| `runtime_font_hot_cold_hdl_1796073474` | `verified-frame.png` | `c744bc88014571df5adb02598fa5b68a6846c75989e05ce625ec241fedda07bc` |
| `runtime_font_hot_reload_hdl_1796074432` | `font-reload.log` | `3b0cfe3f98ed2565ea682588f54ec987627c4105e43bbe24e3ef06a4781df8e6` |
| `runtime_font_hot_seed4_1796077707` | `font-original.bin` | `5e3dc345ca95d66afc41e7dd3926359390842d6821d07fbedb11b7c09d7fd446` |
| `runtime_font_hot_seed4_1796077707` | `font-test.bin` | `cc6a52ac1db7058b85983d52cba8fd2b4f8441174578d4fc8f3d42ddccfdbd5f` |
| `rounded_rdc2_staged_vbi_v1_sim_sim` | `scene-a.rdc2` (9472 bytes) | `f3ca1cf4800a904d0a47aa0a8d9cb8337063a0a6889f4a0527af4b16e213ec51` |
| `rounded_rdc2_staged_vbi_v1_sim_sim` | `scene-b.rdc2` (10940 bytes) | `69f2d7383b1caeaa3d4c053e4c1587cdf4529b04dd5b5325d0cdb40031b8053e` |
| `rounded_rdc2_staged_vbi_max_v2_sim` | `scene-b.rdc2` (25852 bytes) | `9d28c83cd467ff6e0e27cf0ef7b8703e8ca08c4e6e1c112f9f360b97b8e3ecf1` |

Preserve the reference RGB444 frames, packed font fixtures, verifiers and source staging. The staging identity for the canonical physical implementation is `build/raster-engine-source/raster_engine_20261130_234213_8a5aff77`; the preceding `raster_engine_consolidated_1796082098` staged top is identical. The actual compiled top uses the shared production file bus, JTAG proxy and board clock modules. Preserve corrected timing database, pinned toolchain and audit evidence per task 1. Do not delete the original physically observed bitstream on the basis of its equivalent rebuild.

## Historical records recovered

Accepted custody of `raster-filesystem-handoff-2026-11-28.md` and `raster-timing-2026-11-19.md` from task 1. The full original archive hash and ZIP integrity were verified, and each selected file matched its manifest length/hash and immutable stash `8fa21de1fdca4b9bf198c8fa372fdb6976dba23b^3`. Only these two assigned files were imported, with an explicit historical/supersession notice; their original bodies are preserved verbatim. The original archive remains untouched. November 19 timing directories `out/validation/raster-timing-2026-11-19/{route-11,split-5,split-6}` exist in the shared checkout; no new acceptance is implied. Preserve those historical reports.

The following historical checkpoint directories were absent under shared `tools/fpgatool/build/basys3/`: `amber_components_original_corners_1080p60`, `amber_curve_boot_v3_seed1`, `amber_flash_curves_v2`, `amber_descriptor_boot_v5`, `amber_flash_entrants_split_v1_seed4_ripup`, `amber_flash_all_split_v1_hold_all`, `rounded_production_split_cold_v1_seed4`, `rounded_production_lease_probe_v2`, `rounded_production_live_v1`, `rounded_production_switch_probe_v1`. `build/manual-cleanup-20261130-014340.json` exists; no claim is made about when or why each directory disappeared. Historical instructions to recover these artifacts or resume the old RDC1 investigation are superseded. Do not rebuild them merely for retention. The original 32AA defect was never conclusively diagnosed; later production architecture qualification is distinct from proof of its cause.

## Remaining closeout gates and blockers

1. **Complete — combined scene-specific HDL.** The canonical runtime-font top passed the independent scene regression with unchanged font, exact ordered writes and pixels, no replacement black frame, and no faults. See the completed HDL qualification below.
2. **Complete — storage admission.** The operator superseded the original 40 GB absolute budget with the fixed measured baseline plus 40 GB and retained the independent 20 GB reserve. Both execution leases have been released. See the fixed capacity baseline and execution records below.
3. **Complete — physical qualification.** Historical plan, executed successfully as recorded below: Obtain fresh explicit operator authorization and exclusive `basys3.lock` for read-only board/device/flash state inspection and, if necessary, volatile programming of the verified canonical file. Verify the exact bitstream and device before loading. Separately request bounded named-file write permission for `rounded-scene.bin` and `Anana-Regular-v2.bin` only, with current index/allocation plan, available capacity, snapshot of original bytes and restoration plan established before writes. No persistent FPGA configuration writes or filesystem formatting. Exercise two distinct compatible scenes while preserving font, then change/restore font while preserving scene; restore original named-file contents and verify the actual final state. Confirm with human monitor observations at boot and each transition (correct pixels/appearance visually and no visible interruption); no camera use without separately authorized permission. Record exact observed bitstream hash, asset hashes, acknowledgements and operator observations. Do not infer seamlessness from a still image or a reload acknowledgement. At the time of that plan no board operation had occurred; the final physical batch is recorded below.

Layout-changing coordinated scene/font replacement, simultaneous independent publication stress, instrumented physical pixel capture and physical maximum-length scene stress remain outside established qualification. A new physical test is not required solely because the consolidated `.bit` header timestamp differs. The missing combined-architecture observation is the reason for the proposed physical batch, not the packaging difference.


## December 1 resumed work — Podman and combined HDL fixture

The existing rootless Podman machine was started successfully under a temporary capacity lease for storage inspection. Rancher Desktop is a separate Moby engine. The Podman lease was released following inspection; no toolchain installation, pruning or HDL compilation was performed.

The measured `fpgatool-nix` volume occupies 24,141,928 KiB. A read-only Nix reference-closure inventory found 3,831,544 KiB of candidate installed infrastructure, including the final OpenXC7 environment, base system and several simulation environments; this is not a fully attributed exemption. At that historical point the conservative combined accounting exceeded the original 40 GB cap even with that provisional exclusion; that cap has since been superseded. Host availability was 60,847,048 KiB after startup. Five superseded ordinary/failed raster attempts account for approximately 10.9 GB before retaining diagnostics. They are candidates for owner-approved targeted cleanup, not authorization to delete them. All protected evidence remains intact.

The focused regression is now implemented in `projects/raster-engine/scripts/verify_runtime_scene_reload.py`, which stages the maintained canonical top and uses the distinct RDC2 scene cycle with a constant runtime RFV2 file. The verifier additionally checks cold font publication, absence of subsequent font writes/publications, and font errors. Host-side fixture generation reproduced both prior scene binaries and both independent RGB444 reference frames byte for byte. Python syntax checks and generated C++ syntax/port-mapping checks (legacy and combined variants) passed; these checks used stub HDL ports and do not establish actual HDL behavior. At this historical preparation stage the full compiled HDL execution remained outstanding; it subsequently passed as recorded below. Historical simulation substitutions and physical authorization limitations above still apply.

The admitted run used `python3 projects/raster-engine/scripts/verify_runtime_scene_reload.py <unique_attempt_identifier>` with the pinned toolchain. Its first execution timed out; the identical compiled simulator subsequently passed. Preserve both execution records, the actual staged source, fixture hashes, compilation diagnostics and exact-pixel/write-count result.


## Operator-approved fixed capacity baseline (December 1)

The operator superseded the original 40 GB total cap: take the current measured baseline and allow 40 GB additional retained growth, preserving 20 GB actual host free space. Task 6 recorded the same fixed policy in `2f6c422` and coordination in `ff07a21`. This is not a rolling baseline.

| Original measured root | Allocated bytes |
| --- | ---: |
| `Primary tools/fpgatool/build` | 18,271,330,304 |
| `Primary tools/fpgatool/.fpgatool` | 1,401,180,160 |
| `Primary out` | 5,636,653,056 |
| `Primary .migration-backups` | 687,288,320 |
| `Primary .cache` | 24,043,520 |
| `Primary projects/asgard/build` | 88,223,744 |
| `Primary projects/raster-engine/fpga/build` | 4,583,424 |
| `Task 4 worktree tools/fpgatool/build` | 0 |
| `Task 4 worktree tools/fpgatool/.fpgatool` | 109,068,288 |
| `Task 5 worktree tools/fpgatool/build` | 0 |
| `Task 5 worktree tools/fpgatool/.fpgatool` | 110,841,856 |
| `Host ~/.local/share/containers/podman` | 32,384,495,616 |
| `Host /nix/store` | 11,463,475,200 |
| `Host ~/.cache/nix` | 185,303,040 |
| **Total** | **70,366,486,528** |

Original measurement formula: sum `du -sk` allocated KiB multiplied by 1024 for each existing listed root. The primary checkout is `/Users/billie/code/billiegoose/abc-company`; all sibling worktrees under `~/.t3/worktrees/abc-company/` were checked for the seven repository-relative roots listed above. Task 4 and task 5 worktree suffixes are `0008036aef6e54b9` and `23fa5e867ef08a7b`, respectively. Other candidate roots were absent. The full Podman host backing allocation is charged once; do not add guest Nix volume or overlay totals again. The host Nix store/cache and mixed repository roots are conservatively charged without assuming that their contents are evictable. No new inventory was performed to reconstruct these measurements.

Fixed cap = 70,366,486,528 + 40,000,000,000 = **110,366,486,528 bytes**. Independent host reserve = **20,000,000,000 bytes**. The task 2 regression lease was acquired at 2026-12-01T15:38:15Z with 62,273,171,456 bytes available and a 5 GB peak additional allocation guard. No cleanup was required solely for the superseded cap.


## First combined HDL execution — wall-clock timeout

HDL elaboration, Yosys Verilog generation, Verilator translation and native C++ linking succeeded. The actual simulator reached frame 17 with two startup black frames and 15 exact admitted frames. The unchanged digest control passed with zero writes and ownership cycles. Both complete distinct replacements passed with 5,103 and 4,736 ordered scene writes, respectively, and one acknowledged ownership cycle each. Replacement at row 682 produced exact old and new frames before the original 900-second wall-clock execution timeout. No production fault, pixel mismatch, ownership or font-independence assertion was reported. This is partial evidence, not a complete regression pass. The compiled simulator is reusable; retain the original logs and fixtures unchanged.

| Artifact | SHA-256 |
| --- | --- |
| `tools/fpgatool/build/basys3/runtime_scene_reload_1796139496/reload-cycle.log` | `cc04fd7061322ff634a097d5d9c9e13238d25ba0e0e8f10d48e3eeb222755e0d` |
| `tools/fpgatool/build/runtime_scene_reload_1796139496.log` | `e1d02bd4ec2978e06a3e9be858960c6b6f28ea89438ef3d8766abb2a97604c62` |
| `tools/fpgatool/.fpgatool/cache/hdl-sim/fddcdc86db656715384b566f/obj/Vtop` | `985d248dfcf24d4a3c53601e6359702b18453fb56bfc487d4f57aae4cdd98ee5` |
| `tools/fpgatool/.fpgatool/cache/hdl-sim/fddcdc86db656715384b566f/driver.cpp` | `c869fcf287e717dc581a07ee3f9eb7570cf715b4ec247f5bf38313080ce860cf` |
| `tools/fpgatool/.fpgatool/cache/hdl-sim/fddcdc86db656715384b566f/top.v` | `75e81e54c1fdfa1d8cdfec89fc349e6b581be2c57f111f48ef494e6a4589ed6d` |
| `tools/fpgatool/build/basys3/runtime_scene_reload_1796139496/expected-frame.rgb444` | `f166d60f6d4af9d8e883256bbcc1356956c0775311e95b3c7c7c364fbe958b93` |
| `tools/fpgatool/build/basys3/runtime_scene_reload_1796139496/expected-frame-b.rgb444` | `bbe6948eab1eb58815a8775328455f3fa5e24ed0895242e897d45f69dd7a68e0` |
| `tools/fpgatool/build/basys3/runtime_scene_reload_1796139496/scene-a.rdc2` | `f3ca1cf4800a904d0a47aa0a8d9cb8337063a0a6889f4a0527af4b16e213ec51` |
| `tools/fpgatool/build/basys3/runtime_scene_reload_1796139496/scene-b.rdc2` | `69f2d7383b1caeaa3d4c053e4c1587cdf4529b04dd5b5325d0cdb40031b8053e` |


## Combined runtime scene/font architecture — completed HDL qualification

**PASS**, December 1, 2026. The execution-only retry reused the exact compiled binary from the timed-out attempt, without rebuilding or changing any stimulus, HDL, C++ assertions, or independent pixel reference. The initial retry setup failed before simulator launch because Python could not raise the inherited stack limit; the successful invocation used the original Bash `ulimit -s 65532` mechanism. Only the execution wall-clock bound was increased to 1,800 seconds. The full execution exited zero after 1,720.9 seconds.

- Unchanged digest control: zero writes and zero acknowledged ownership cycles.
- Four distinct scene replacements: 5,103 / 4,736 / 5,103 / 4,736 ordered writes, each with exactly one acknowledged ownership cycle. Reload requests at (32,0), (1000,341), (1000,682), and (1919,1079).
- 24,414 verified ordered scene asset writes including boot; 21 exact admitted frames plus two startup black frames, accounting for 47,692,800 active pixels checked. No replacement black frame, ownership violation or production fault.
- Exactly 1,024 cold font writes and one font publication; zero post-boot active or staging font writes or further publications.
- Minimum observed free bytes: 59,806,420,992. Final free bytes: 59,825,770,496. The independent 20 GB reserve was maintained.

Preserve these worktree-local attempt roots and their actual compiled simulator. Do not infer that they reside in the primary checkout or remove them on worktree retirement without transferring and verifying custody. The retained qualification continues to distinguish mock file transport/clock stimulus from physical QSPI/VGA observations.

| Artifact | SHA-256 |
| --- | --- |
| `tools/fpgatool/build/basys3/runtime_scene_reload_1796139496/execution-only-retry.log` | `aa80dad5484041e1071b870934f5395c5285f82b1e375cad262cf1d04a9eb03e` |
| `tools/fpgatool/build/basys3/runtime_scene_reload_1796139496/execution-only-retry-result.txt` | `5ce3665e1ab6fc8cb1c98a3e235277f6ce0a9bda443517f9ac2f7d0dde26ceef` |
| `tools/fpgatool/build/basys3/runtime_scene_reload_1796139496/capacity-lease-retry.txt` | `35ea33b8b0286648d2af28b65a2a09dee11f55423f66c21cd152ca94a143e1d5` |
| `tools/fpgatool/.fpgatool/cache/hdl-sim/fddcdc86db656715384b566f/obj/Vtop` | `985d248dfcf24d4a3c53601e6359702b18453fb56bfc487d4f57aae4cdd98ee5` |
| `tools/fpgatool/.fpgatool/cache/hdl-sim/fddcdc86db656715384b566f/driver.cpp` | `c869fcf287e717dc581a07ee3f9eb7570cf715b4ec247f5bf38313080ce860cf` |
| `tools/fpgatool/.fpgatool/cache/hdl-sim/fddcdc86db656715384b566f/top.v` | `75e81e54c1fdfa1d8cdfec89fc349e6b581be2c57f111f48ef494e6a4589ed6d` |

At the time of this HDL result, physical monitor confirmation remained outstanding. It has since passed as recorded below. No camera was used. The previous physical checkpoint remains protected. No new FPGA bitstream or production source change is required for the completed automated regression.


## Final physical qualification — PASS

December 1, 2026. The operator explicitly authorized board inspection, conditional volatile programming, and four bounded named-file updates. Exclusive Basys 3 lease acquired at 17:10:10 UTC. JTAG detection returned XC7A35T IDCODE `0x0362D093`. The canonical bitstream `raster_engine_20261130_234213_8a5aff77/raster-rounded-1080p60-basys3.bit`, SHA-256 `e1169b1b8af2c5043f336c51baf77381eaaf78f7ed97074381bebe7db0fff687`, was verified and loaded into volatile SRAM only. OpenFPGALoader reported DONE; ready mailbox `0x00010001`, generation 1. The operator confirmed the baseline scene with normal text.

The original scene and font were independently read back before programming and matched their journal content IDs. All four transitions reused existing, byte-verified blobs through the resident flash lease and named-file registration path, consuming four journal slots (53–56). No sector erase, asset-blob programming, persistent configuration programming, camera use, or new FPGA build was performed.

| Transition | Journal slot | Reload generation | Operator observation |
| --- | ---: | ---: | --- |
| Scene B to A; original font retained | 53 | 2 | “none that I noticed” in response to visible interruption |
| Scene A to original B; original font retained | 54 | 3 | “seamless switch back” |
| Original font to striped compatible font; scene B retained | 55 | 4 | “perfect” in response to striped text, seamlessness and unchanged scene |
| Striped font to original font; scene B retained | 56 | 5 | “seamless” |

Final readback: the entire 65,536-byte filesystem index sector matched the independently constructed expected journal, including exactly four appended records and four supersession markers. The next slot is 57. Both original named-file contents, addresses, lengths, SHA-256 and BLAKE2s-128 identities match the initial snapshot. Final mailbox `0x000503f1` is ready, not busy or granted, with no error and generation 5 unchanged across read-only inspection. The original scene and font are restored; journal history intentionally remains appended. The canonical firmware remains running.

Physical continuity is human visual evidence, not instrumented capture. Exact pixels and memory-write independence are established by the separate HDL tests. Layout-changing coordinated assets, simultaneous publication stress and physical maximum-length stress are outside this qualification. No additional automated or physical gate remains for the requested independent compatible replacements.

### Physical evidence artifacts

| Worktree-local artifact | SHA-256 |
| --- | --- |
| `tools/fpgatool/build/basys3/task2-physical-qualification/canonical-volatile-load.log` | `580d8f97e6f662c99a604bf6660ca3dba273a1d44f2ce4e50649a715fe1006e1` |
| `tools/fpgatool/build/basys3/task2-physical-qualification/final-index.bin` | `55a7a86d67623743bc2ca49360c6fc79dad221208b61d139320e9aa39d92a2b7` |
| `tools/fpgatool/build/basys3/task2-physical-qualification/final-index.json` | `69824fc8dd89ca32181ff5fce8e50338ce7447e5cb02ca45c2dfd8e4123e2896` |
| `tools/fpgatool/build/basys3/task2-physical-qualification/operator-observations.txt` | `aa32386fe4c1515868320b45b582c1a16c6a9649838e3285f432c37e8d5ec1a2` |
| `tools/fpgatool/build/basys3/task2-physical-qualification/original-Anana-Regular-v2.bin` | `5e3dc345ca95d66afc41e7dd3926359390842d6821d07fbedb11b7c09d7fd446` |
| `tools/fpgatool/build/basys3/task2-physical-qualification/original-font-restoration.log` | `15af1219f824c340bd577d72da0b509ca6a53152e8f8c4e5132491c70c5434a0` |
| `tools/fpgatool/build/basys3/task2-physical-qualification/original-index.bin` | `11e2e0ff4e0dd54551caedc24e4a2e8e9be00196fc0ef2334b08532b6d29cf1e` |
| `tools/fpgatool/build/basys3/task2-physical-qualification/original-index.json` | `9a215e9cb17a53e8b9cf958c1b32cf2a5c7326b7130c5eae6b92dc954f0a7de2` |
| `tools/fpgatool/build/basys3/task2-physical-qualification/original-rounded-scene.bin` | `69f2d7383b1caeaa3d4c053e4c1587cdf4529b04dd5b5325d0cdb40031b8053e` |
| `tools/fpgatool/build/basys3/task2-physical-qualification/scene-a-upload.log` | `1249669b156ffb24fc1ea863acd749fce5c47848c459e5b7fcdc3a8d19f7c161` |
| `tools/fpgatool/build/basys3/task2-physical-qualification/scene-b-restoration.log` | `c6661cc4d9224d14889cea97ac57f346d4a94f3b5c13fc7bcbc5d7e0938a0ca2` |
| `tools/fpgatool/build/basys3/task2-physical-qualification/striped-font-upload.log` | `30208831b4f48febb95c27e2d6ff5af64fd3bd0eacf44be617dc601f4b3e9790` |
