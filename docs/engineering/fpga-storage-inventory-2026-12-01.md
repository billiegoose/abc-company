# FPGA host storage inventory — 2026-12-01

Yardmaster task 6. Read-only inventory of the designated Intel MacBook (`Darwin x86_64`, macOS 26.7.3). The task branch began at `0d9643c`; primary checkout observed at `c6cf16c`. Measurements were taken across several commands, not an atomic snapshot. Other agents may have changed their allocations since inspection. No existing files were deleted, relocated or copied, caches pruned, VM installed or physical FPGA operated. No expensive build was run.

See [retention policy](../../tools/fpgatool/docs/storage-retention.md) and [configured budgets and protected registry](../../tools/fpgatool/storage-policy.json). Sizes are allocated KiB from `du` unless noted; multiply by 1024 for byte accounting. Nested rows are breakdowns, not additional allocations.

## Host and worktrees

Initial `df -k` for home, worktree and temporary directory returned the same `/dev/disk1s2` Data volume: 488,245,288 KiB total, 394,929,064 KiB used, 61,611,224 KiB available (~63.09 GB decimal). At task resume around 02:08, available space was 61,426,592 KiB (~62.90 GB), with Podman stopped. These are historical measurements, not a capacity reservation. Do not sum the three filesystem readings.

Primary checkout `/Users/billie/code/billiegoose/abc-company`: 26,041,384 KiB (~26.67 GB), including Git metadata 79,024 KiB. Four additional task worktrees under `~/.t3/worktrees/abc-company/` were enumerated by Git:

| Worktree suffix | KiB | Notes |
| --- | ---: | --- |
| `0008036aef6e54b9` | 129,480 | Task 4; includes 106,512 KiB `.fpgatool` state/cache. |
| `12979b5ba8e1e431` | 22,700 | Task 2, mostly source. |
| `71e281e101ad31dd` | 22,560 | Task 6, before policy additions. |
| `e9078d0fdf3a5f5c` | 22,692 | Task 1, mostly source. |

Total additional worktrees 197,432 KiB. Source/Git/environment allocations affect host free space; retained FPGA outputs and caches also counted toward the original shared 40 GB cap. No capacity lease was acquired for this read-only inventory.

## Primary checkout

| Relative root | KiB | Classification |
| --- | ---: | --- |
| `tools/fpgatool/build` | 17,843,096 | Mixed protected, ordinary, failed, scratch and unidentified outputs. |
| `tools/fpgatool/.fpgatool` | 1,368,340 | Cache 1,365,416: HDL simulation 1,259,612, PipelineC checkout 105,804; simulation runtime 2,924. |
| `out` | 5,504,544 | Historical validation 5,417,808; migration 86,648; other small outputs. Hold for review. |
| `.migration-backups` | 671,180 | Mixed source custody and historical generated output, including 86,156 KiB Asgard build. Hold. |
| `.cache` | 23,480 | Mixed upstreams and Asgard wheel smoke. |
| `projects/asgard/build` | 86,156 | Historical/prepared output; not recovered physically qualified bitstreams. Hold. |
| `projects` (inclusive) | 243,852 | Includes above Asgard build, local environments, source and dependencies. |
| `apps` | 299,916 | Includes APPLEPIE Swift `.build` 298,488; non-FPGA infrastructure. |

Historical `out/validation` breakdown: November 22 raster timing 1,217,500 KiB; November 12 demand 995,040; November 19 timing 946,144; shared RAM clock 904,940; RFV2 393,360; font36 live 355,236; Unicode scan 286,724; single-line 283,316; font36 35,548. Mixed historical outcomes require owner/provenance review before eviction. Task 1 source archives and stashes remain under source custody, not disposable scratch.

### Protected and classified FPGA attempts

All names below are relative to primary `tools/fpgatool/build/basys3/`. Each of the four registered definitive bitstreams was independently SHA-256 checked and matched:

| Directory | KiB | Bitstream SHA-256 |
| --- | ---: | --- |
| `rounded_rdc2_staged_vbi_v1` | 1,978,344 | `de4af5aec4acc95be1b27c010c3532db666c79c3bbbf102c78301ecc566fd1c2` |
| `runtime_font_cold_seed1_1796071141` | 611,732 | `87c21590dcdca65b1cf0bc3de6ce86e19afc11aa00b7ceaf8d2bfd4e1973ab40` |
| `runtime_font_hot_seed4_1796077707` | 616,928 | `fe7ffd97a150e25850027291e5ac90970ae3ea44c2d4757274da50c413225a4f` |
| `raster_engine_20261130_234213_8a5aff77` | 2,460,380 | `e1169b1b8af2c5043f336c51baf77381eaaf78f7ed97074381bebe7db0fff687` |

These four complete trees occupy 5,667,384 KiB (~5.80 GB). The first three retain physical observations; the fourth is configuration-equivalent reproduction evidence, not a separate physical qualification. Preserve all four in place. Associated five HDL evidence directories occupy 32,692 KiB, nine staged source directories occupy 18,172 KiB, and corrected timing database occupies 29,244 KiB. Exact paths are listed in the registry. Earlier diagnostic evidence is protected at its original scope: `seven-segment-refactor` 295,472 KiB, `seven-segment-wrapper` 249,720, `basys3/fault_reporter_demo` 77,780 and `basys3/fault-reporter-decoder-comparison` 20,244. November 19 timing validation (946,144 KiB) is protected and overlaps the wider historical review hold. All originally registered protected and review-hold paths were observed present; the eleven historical checkpoints explicitly listed as absent were checked and absent at their expected paths. `manual-cleanup-20261130-014340.json` remains present. No claim is made about when or why earlier checkpoints disappeared.

| Other attempt | KiB | Observed outcome/class |
| --- | ---: | --- |
| `raster_engine_20261130_180354_1dcdc20f` | 1,978,496 | Ordinary success: pack/device/hash accepted. |
| `raster_engine_20261130_183202_32a1d399` | 1,978,488 | Ordinary success: pack/device/hash accepted. |
| `raster_engine_20261130_195843_e32b9a32` | 1,829,956 | Failed BRAM parity/cascade mapping audit. |
| `raster_engine_20261130_201353_5183e77e` | 2,433,356 | Failed renderer setup at `clk_74p25`. |
| `raster_engine_20261130_215855_b2fec39f` | 2,453,240 | Failed pixel setup at `clk_148p5`. |
| `runtime_font_hot_reload_hdl_1796074273` | 8,144 | Incomplete: fixtures/verifier present, no result log observed. Review hold. |
| `raster_engine_font_path_check_f62db582`, `raster_engine_prepare_check_73b0453b`, `raster_engine_source_layout_check_b1b55c52` | 8 each | Preparation-only scratch candidates; associated staging roots require review. |
| `raster_engine_consolidated_1796082098`, `raster_engine_flattened_1796082131`, `runtime_font_cold_source_1796068046`, `runtime_font_hot_source_1796073451` | 12 each | Staging markers, not separate implementation successes. Protect/hold relevant staged sources. |

Ordinary successes total 3,956,984 KiB; full failed attempts total 6,716,552 KiB. Neither classification authorizes deletion. Remaining demo outputs (blink, filesystem, flash, clock probes), migration investigation, visualizer dumps and other unidentified output remain held for review. November 1 historical physical observations do not prove the identity of any same-named current bitstream. The largest completed raster attempt is about 2.52 GB allocated; this is not its peak. A fresh full build must account for greater peak working storage, downloads and margin.

## Host environments and shared caches

| Root/report | Size | Classification / caveat |
| --- | ---: | --- |
| `~/.local/share/containers/podman` | 31,625,180 KiB (~32.38 GB) | VM/storage host allocation, includes guest contents below. |
| Podman default applehv machine | 100 GiB nominal capacity | 6 CPUs, 8 GiB RAM. Sparse maximum is not host free space. |
| Guest `/` and `/var` | 74,059,240 KiB available | Same guest volume; host reserve still applies. |
| Guest `fpgatool-nix` volume | 24,141,928 KiB (~24.72 GB) | Mixed installation/possible reusable caches. `podman system df` reports 23.55 GB; no reclaimable volume space. Charge measured allocation conservatively. |
| Podman images | 969 MB reported | 589 MB Nix, 380 MB NVC; installed images vs reusable layers require dependency review. |
| Podman stopped containers | 33, 2.254 GB reported | Unknown writable layers; reported reclaimable is not permission to remove. |
| `~/Library/Application Support/rancher-desktop` | 15,886,452 KiB | Lima 15,801,688 KiB; separate VM infrastructure, guest usage split unknown. |
| `/nix/store` | 11,194,800 KiB | Host installed closures and possible caches, shared with other workloads; FPGA share unknown. |
| `~/.cache` | 3,518,148 KiB | Includes uv 1,094,912 and Nix 180,960; FPGA share unknown. |
| `~/.t3` | 1,609,892 KiB | Includes already measured worktrees, agent tools/userdata. |
| `~/.yardmaster` | 8,220 KiB | Includes handoffs 1,968; coordination/source custody. |
| `$TMPDIR` | 87,636 KiB | Mixed temporary files; not blanket-disposable FPGA scratch. |

Podman, Docker (Rancher Desktop) and Nix executables found. No Vivado executable or standard `/opt/Xilinx` installation observed. UTM container and Parallels directory exist, but follow-up sizing and guest Nix breakdown timed out. Other VM/installer roots were not exhaustively surveyed. No confirmed Vivado environment; any future evaluation must inventory actual installation, decompression and guest backing growth against both limits. Podman was running during initial guest measurements but stopped at resume; no restart requested or performed for this inventory.

## Original admission conclusion (superseded budget)

Conservative charge for primary `build`, `.fpgatool`, `out`, `.migration-backups`, `.cache`, `projects/asgard/build` and task 4 `.fpgatool`: 25,603,308 KiB (~26.22 GB). Including the last measured guest Nix volume adds 24,141,928 KiB, yielding 49,745,236 KiB (~50.94 GB), already above the 40 GB cap. This is a conservative accounting scenario, not a measured evictable-cache total; installed toolchains and source custody may be excluded once identified. Additional potentially attributable caches remain unresolved. Protected evidence is already included and not charged again. VM backing images and guest contents are not added together for physical storage accounting.

**Under the original limits, new expensive operations were not admitted on these measurements.** Host free space exceeds the reserve, but retained/cache attribution remains incomplete and conservative charging exceeds the budget. Resolve the Nix closure/cache split, stopped layers, external paths and other FPGA roots; remeasure under the shared capacity lease. If needed, propose a precise approved eviction plan for released ordinary attempts and reproducible caches. Never delete protected or unidentified evidence to make admission succeed. No new hardware qualification or historical evidence recovery is claimed.

## Operator revision — December 1, 2026, 10:38 EST

The operator clarified that the intended retained/cache budget is current usage plus 40 GB, with a 20 GB actual free-space reserve. Task 2 supplied a conservative fixed baseline of **70,366,486,528 bytes**, comprising repository generated outputs/caches across worktrees, the full allocated Podman backing store counted once (not guest contents again), and host Nix store/cache. The reported total is adopted as the operator-approved provisional baseline, rather than reconstructed from this earlier, narrower non-atomic inventory. The exact per-root components of Task 2's total have not been independently reconciled in this task. No fresh VM scan or new build was performed during the revision.

| Parameter | Decimal bytes |
| --- | ---: |
| Fixed baseline | 70,366,486,528 |
| Additional retained/cache allowance | 40,000,000,000 |
| Provisional total cap | 110,366,486,528 |
| Independent host free-space reserve | 20,000,000,000 |

Task 2's live `build-capacity.lock/owner.txt` at inspection recorded acquisition at `2026-12-01T15:38:15Z`, one canonical scene-only HDL regression, operator-approved limits as above, host availability 62,273,171,456 bytes, peak allowance 5,000,000,000 bytes and expected retained growth below 1,000,000,000 bytes. This is Task 2's reported reservation, not an independent build or qualification result. At its reported preflight, 57,273,171,456 bytes would remain after the bounded peak allocation, above the 20 GB reserve. No other expensive operation is admitted by this record; Task 2 owns monitoring and reconciliation until all descendants finish and its lease is released.

Keep the fixed baseline and accounting scope consistent across future preflights. Include all new worktree output and additional shared FPGA roots; do not double count Podman guest contents, or reset the baseline from later usage. After the active operation, reconcile the per-root baseline measurements with Task 2 and the operator under the shared lease, identify safely excludable infrastructure and any omitted allocations, and record any explicitly approved change. No deletion is authorized. A refined current measurement alone cannot change the fixed cap. Earlier inventory tables remain historical evidence.

### Cross-thread coordination

On the resumed Task 6 run, Task 2's thread history and active capacity lease confirmed the same operator-directed fixed baseline and 20 GB reserve. Task 6 sent [the Task 2 thread](https://app.t3.codes/threads/a04b34df-91f8-4044-8cca-ed382e1b1441/mcp%3Af995c80e-d982-424b-a0ad-ccc356235fdd) the committed policy identity (`2f6c422`), exact limits and request to preserve its original per-root measurements and accounting formula after the active regression. T3 reported the message queued; acknowledgement and detailed reconciliation remain pending. This does not prevent adopting the already agreed fixed provisional cap. Do not interrupt the regression, initiate another capacity-consuming operation, or rebase the cap in response to subsequent growth. No cleanup is necessary solely because the superseded original limit was exceeded.
