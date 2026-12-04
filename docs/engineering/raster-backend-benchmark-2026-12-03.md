# Vivado and OpenXC7 runtime raster benchmark

December 3, 2026, local time. Yardmaster task #20. The fresh OpenXC7 build
passed its implementation checks and reproduced the previously qualified
configuration payload. Vivado reached technology mapping and printed its
synthesis summary. The two Vivado runs that wrote their work files through
the macOS share stalled at the end of `synth_design`, before Vivado returned
a checkpoint to Tcl. A guest-native scratch attempt is in progress.

## Matched firmware

Both attempts targeted the maintained Basys 3 `raster-engine/runtime`
firmware and `xc7a35tcpg236-1`. The contract includes framebuffer-free
1920 × 1080 RGB444 VGA at 60 Hz, rounded geometry and text, cold loading of
RDC2 scenes and RFV2 fonts from the MFS1 QSPI filesystem, and independent
frame-boundary replacement of a scene and a layout-compatible font through
the resident JTAG mailbox and SPI bridge. Active assets stay immutable until
publication. The bitstream contains neither a built-in scene nor a built-in
font. [Production recipe](../../projects/raster-engine/fpga-targets/runtime/target.toml)

The clean OpenXC7 build used repository revision
`1b81640d1c5773468fb8527154877cf5deed8d5e`, explicit registers, seed 4,
and the RFV2-corrected database. The source input digest was
`53f8ea3f6e174ae102a94cff28cf5327789dce7d2a64179886bd762f77df2ea1`, and
the staged source digest was
`cae0e1fa0352cc8d9caffd6647e4de1f8306992a1b23b0aec508dd34ffdc1556`.
All 804 files in the 58,708,612-byte PipelineC VHDL closure matched the
retained physically qualified closure by relative path and SHA-256.
Their sorted identity digest was
`597446e344eba70bc5620b6ab0c78858694d88b491223af552df0a36318a306f`.

Vivado reused that elaboration. The benchmark driver validates the GHDL
handoff and VHDL hashes against the OpenXC7 manifest and orders the VHDL by
dependency. The first attempts staged every VHDL file byte for byte. After
Vivado misread the decimal strings as invalid MMCM numbers, the driver
changed four declarations to `real` and removed the quotes around six
decimal arguments in the staged clock wrapper. The values, port maps and
all 803 other VHDL files match the OpenXC7 inputs. The original wrapper hash
is `4026f98b7f175965468b4b280d7ab70d9ccf4b119e4195905e2cc9a91b6c873d`.
The Vivado wrapper hash is
`b7f1d07c755cca3c8781c714e92c0d7e34314f8fed948619f72f377d663ff573`.
The adapter checks the 148.5 and 74.25 MHz derived periods before placement.
[Benchmark driver](../../projects/raster-engine/scripts/vivado-benchmark/run.py)

## MacBook and execution conditions

| Item | Measured configuration |
| --- | --- |
| MacBook | MacBookPro16,1, Intel Core i7-9750H at 2.60 GHz, six physical cores and 12 logical CPUs, 32 GiB RAM, macOS 26.7.3 build 25G342, APFS |
| Virtualization | Podman 5.4.2 client and server, Apple Virtualization framework (`applehv`), six vCPUs, 100 GiB virtual disk, rootless, user-mode networking |
| Linux guest | x86-64 Fedora CoreOS 41.20250215.3.0, Linux 6.12.13-200.fc41, zero swap |
| Guest RAM | 8 GiB configured for OpenXC7 and early Vivado attempts. 12 GiB for the resumed Vivado attempts. Visible RAM was 8,313,053,184 and 12,528,304,128 bytes respectively. |
| ISA | x86-64 on host and guest, hardware virtualization, Rosetta disabled |
| Shared frontend | PipelineC `b5a81c92f22ae613ffb1bfcad30db7410922f2c7` |
| OpenXC7 | GHDL 6.0.0, Yosys 0.67, GHDL plugin `0-unstable-2025-05-23`, Project X-Ray 0.9.2, Nix image `sha256:7a007c766426c1877758ddc5cb87a965ac131fc78c582ce0083d922d51ae945c`, OpenXC7 environment `9ab9e2d7f549e6665ccd2a3a94f75f1dafacf29f`, nextpnr Himbächel `93b4a52731d006e1504fd6a455a5d820820e080f` with the repository patches. No extra CPU or memory cap. |
| Vivado | Ubuntu 24.04 amd64 rootless container, local offline Vivado 2024.2 SW build 5239630, image `610403dbc548d328c5ffb98480b24a9d2f1f5bd32906faaf999e44b2b225f2a8`, four CPU quota, read-only SquashFS installation. Individual bounds appear below. |

The VM was stopped at admission and booted in 21.46 s. The existing Nix
volume and runtime images were available. The clean worktree needed its
own PipelineC checkout before the timed run and generated its corrected
chip database during the run. The fresh database matched the qualified
database with SHA-256
`dd034a9146c3721b5db2c9487566bf3dba36337282f15491974c3b1a8d8be937`.
The OpenXC7 stage logs show flake inputs unpacking in fresh containers.
Vivado reused the installation and had fresh attempt directories. The
12 GiB reboot took 22.27 s. The host and guest page caches had no explicit
flush between attempts. The retries are individual observations under
their stated conditions.

The capacity lease serialized the jobs. The foreground MacBook remained
in ordinary interactive use and process/load samples are retained.
The OpenXC7 work files and the first Vivado attempts used the `/Users`
VirtioFS share. The Vivado driver separately measures host staging,
mounting its tool installation, batch wall time and report collection.
The guest-native attempt measured 2.816 s to copy the staged inputs and 0.418 s to collect
the available reports across the host/guest boundary. Both intervals
include the SSH command and guest filesystem work. The 58.7 MB input set took 2.82 s to
copy to guest-native storage, including the remote command and filesystem
operations. Collecting the available outputs took 0.42 s. Host staging and
the tool mount took 4.09 s and 2.60 s, respectively, in that attempt.

The admission charged 88.04 GB of host-wide allocated data, reserved up
to 10 GB of new peak allocation and maintained a 20 GB free-space floor.
OpenXC7 peaked at 5,975,220,224 bytes in the sampled guest container
memory counters and 3,094,745,088 bytes of sampled allocated workspace
output, including temporary compression copies. The most memory-intensive
Vivado shared-filesystem run reached 8,459,399,168 sampled container
bytes. Its sampled host output peak was 409,767,936 allocated bytes. The
guest-native run peaked at 8,432,713,728 sampled container bytes and
418,549,760 allocated guest scratch bytes. It retained at least
72,201,850,880 free host bytes at the sampled points. Container
`memory.peak` includes charged file cache and child processes. These data are scoped container and sampled disk measurements.
The hypervisor itself also uses host memory.

## Elapsed time

| Phase | OpenXC7 elapsed |
| --- | ---: |
| Worktree timing model generation through Nix | 123.28 s |
| Production source staging | 0.19 s |
| PipelineC elaboration and VHDL emission | 98.38 s |
| Synthesis, mapping and mapped audit wrapper | 707.06 s |
| Coarse GHDL/Yosys synthesis and RTLIL write | about 285 s |
| Coarse JSON export and BRAM padding | about 52 s |
| Technology mapping through mapped JSON write | about 309 s |
| nextpnr pack, place, route and report wrapper | 541.28 s |
| Placement, HeAP 110.22 s plus annealing 118.29 s | 228.51 s |
| Routing algorithms, Router2 155.50 s plus Router1 1.96 s | 157.46 s |
| Routed acceptance | 5.99 s |
| Project X-Ray bitstream packing | 133.90 s |
| Whole build including manifest hashing and netlist compression | 1,639.86 s |

OpenXC7 wrapper times come from the build manifest. The early synthesis
and mapping subintervals use APFS log and output boundaries rounded to
the second. The placement and routing algorithm times come from nextpnr.
Their wrapper also starts the Nix container, packs the netlist, initializes
the delay model and writes detailed reports. The wrapper rows already
include the nested times.

| Vivado attempt | Bounds and observed outcome |
| --- | --- |
| `vivado-raster` | 8 GiB guest, 4 GiB container, 32 MiB per file, 600 s batch. Exit 124 after 601.48 s inside synthesis. The cgroup reached its cap, with thousands of sampled memory-limit events and zero OOM kills at the sampled points. |
| `vivado-raster-expanded` | 8 GiB guest, 6 GiB container, 32 MiB per file, 1,800 s batch. Exit 153 after 513.70 s. Vivado's `design.rtd` stopped at 33,554,432 bytes. |
| `vivado-raster-bounded` | 8 GiB guest, 6 GiB container, 512 MiB per file, 1,800 s batch. Finished RTL elaboration, then the VM and supervising run stopped during cross-boundary optimization. The final batch time and cause of interruption are unknown. |
| `vivado-raster-resumed` | 12 GiB guest, 9 GiB container, 512 MiB per file, 1,800 s batch. Stopped during the source scan after reviewing the interrupted run's MMCM conversion warnings. |
| `vivado-raster-typed` | 12 GiB guest, 9 GiB container, 512 MiB per file, four synthesis workers. Reported zero synthesis errors and zero critical warnings. Stopped after 1,111.66 s batch and several minutes without progress after the synthesis summary. |
| `vivado-raster-single` | Same bounds with one synthesis worker. Repeated the same resource counts and the same handoff stall. Stopped after 1,063.32 s batch. |
| `vivado-raster-native` | Same bounds and four synthesis workers, with guest-native work and scratch files. The same wait recurred after the synthesis summary. Stopped after 907.99 s batch and 919.87 s driver wall time. |

Vivado's internal four-worker timers report 117 s of RTL elaboration,
25 s of technology mapping within synthesis and a total of 430 s from
the synthesis engine's own start through its report. The single-worker
engine logged 132 s, approximately 40 s and 551 s, respectively. On
guest-native storage, the four-worker engine logged 107 s, approximately
23 s and 373 s. The engine timer follows a separate source scan of roughly
seven minutes. Tcl `read_vhdl` itself took 1.80 s and 1.55 s in the two
shared-storage attempts. The reported synthesis finish precedes the
stall and cannot be used as a completed `synth_design` wall time.
Shared PipelineC elaboration is the 98.38 s measured above.
[AMD synthesis command reference](https://docs.amd.com/r/2024.2-English/ug835-vivado-tcl-commands/synth_design)

These are measured costs on this MacBook. Source scanning, optimization,
resource mapping, constraints, memory bounds, storage paths and cache
conditions all affect the results. The observations cannot isolate the
intrinsic speed of either toolchain.

## Mapping, timing and qualification

| Resource | OpenXC7 accepted route | Vivado preliminary synthesis primitive table |
| --- | ---: | ---: |
| LUTs | 9,243 conservatively counted mapped LUTs | 17,429 LUT1–LUT6 primitives before slice packing |
| FFs | 8,931 | 8,919 |
| RAMB36 / RAMB18 | 21 / 2 | 20 / 3 |
| DSPs | 0 | 0 |
| MMCM / PLL | 2 / 0 | 2 / 0 |
| Global buffers | 8 routed BUFGCTRL sites | 6 BUFG primitives |
| BSCAN / STARTUPE2 | 2 / 1 | 2 / 1 |

OpenXC7's 9,243 LUTs include 116 conservatively charged distributed-memory
LUTs and 112 identity LUTs for BRAM input hold repair. Vivado's preliminary
table also lists 25 RAM64M, four RAM32M and three SRL16E primitives.
The RAM counts show different inference and packing choices. The OpenXC7
flow explicitly pads selected memories and independently checks logical
projection, pins, parity/data lanes and the hold buffers. Vivado starts
from the original inferred memories. A count comparison does not prove
that the Vivado-mapped memories preserve all lane and port behavior.

| Clock | Requirement | OpenXC7 routed setup | OpenXC7 modeled hold |
| --- | ---: | ---: | --- |
| Pixel | 148.5 MHz | 183.722 MHz Fmax | Covered |
| Renderer | 74.25 MHz | 84.581 MHz Fmax | Covered |
| USER2 DRCK | 12 MHz | 318.979 MHz Fmax | Covered |
| USER2 UPDATE | 12 MHz | 1,043.841 MHz Fmax | Covered |
| USER1 SPI DRCK | JTAG capture domain | No interior paths | Structural CDC exception |
| Oscillator and intermediate MMCM | 100 and 135 MHz | Clock generation | No reported interior domain |

OpenXC7 reported zero hold violations in its modeled same/related-clock
scope. It reconciled 7,967 timing nets and 20,660 endpoints against the
routed netlist. The USER1 exception applies to exactly two capture registers
with no interior paths. nextpnr does not emit Vivado-equivalent per-group
worst hold slack. The larger die database alias supplies routing resources
and raw capacities. Device capacity checks use the XC7A35T limits.
External flash and VGA timing and complete asynchronous CDC validation are
outside the OpenXC7 reported timing scope. [OpenXC7 timing scope](../../tools/fpgatool/docs/openxc7-profiles.md)

The fresh OpenXC7 route matched the qualified route and timing report by
SHA-256. Its 2,192,118-byte bitstream has SHA-256
`7f10f68a78fdc7b860adce068595de5077407bd7a6401241bed6ae24e2b2843a`.
Its 2,192,012-byte Xilinx tagged `e` payload is byte-identical to the
physically qualified file and has SHA-256
`7d67121eb9775cd49d78f152e650e454bd6d5a5ac39d783a12132c49488e4561`.
The device IDCODE is `0x0362d093`. The historical programmed whole-file
hash is `e1169b1b8af2c5043f336c51baf77381eaaf78f7ed97074381bebe7db0fff687`.

Vivado's preliminary synthesis table contains mapped primitive counts, but
the command never returned a design to inspect. Vendor-model setup, hold,
pulse widths and timing coverage are unmeasured for the independent Vivado
attempt at every required clock. This is an implementation handoff failure
and leaves the timing verdict unknown. No qualifying Vivado bitstream was
available for physical testing.

The existing HDL evidence covers 47,692,800 verified pixels in the
scene-replacement regression with runtime font active and 39,398,400
verified pixels in the independent font regression. Those tests substituted
the physical clock and file transport. The operator confirmed the cold
display and both live replacement/restoration cycles on the original
OpenXC7 bitstream on December 1. These observations attach to the original
simulation and board artifacts. [Physical and HDL closeout](raster-runtime-assets-closeout-2026-12-01.md)

## Vivado routing of the OpenXC7 mapped netlist

This separate probe holds the input mapping fixed to the accepted OpenXC7
route-input SHA-256
`e0213f3c36422e3677907bbc0decbe47f2d17dd9c737630522c6513fa79f1e8d`.
Yosys exported the graph to EDIF in 17.95 s. Vivado imported it with the
same Basys 3 pin assignments and explicit MMCM decimal properties, then
applied the checked clock periods. The nominal oscillator, intermediate
and display clock frequencies were 100, 135, 148.5 and 74.25 MHz.
The probe preserved its distinct input and output in
`vivado-raster-edif-probe/probe.json` with the export and Tcl scripts.
Its 16,777,481-byte EDIF has SHA-256
`e7a29916dceb340af8739d86311da90118b5a5e2ddd0a4666dc9c36302d15ae6`.

| Vivado probe phase | Elapsed |
| --- | ---: |
| EDIF link and MMCM properties | 10.42 s |
| Constraint application and clock checks | 8.86 s |
| Optimize | 12.03 s |
| Place | 65.62 s |
| Route | 47.78 s |
| Checkpoint write | 7.72 s |
| Timing, I/O, resource, DRC and CDC reporting | 10.28 s |
| Podman batch wall | 172.86 s |

Vivado routed all 16,309 routable nets with zero routing errors. Its
post-route utilization was 8,131 slice LUTs, 8,878 slice registers,
21 RAMB36, two RAMB18, zero DSPs, eight global buffers, two MMCMs and
zero PLLs. These are Vivado packing and optimization results on the
OpenXC7 mapping.

| Clock | Intra-clock setup slack | Intra-clock hold slack |
| --- | ---: | ---: |
| Pixel, 148.5 MHz | +0.592 ns | +0.075 ns |
| Renderer, 74.25 MHz | +0.035 ns | +0.050 ns |
| USER2 DRCK, 12 MHz | +80.565 ns | +0.184 ns |
| USER2 UPDATE, 12 MHz | +81.586 ns | +0.475 ns |
| USER1 SPI DRCK, 12 MHz | No intra-clock paths | No intra-clock paths |
| Board oscillator and intermediate MMCM clocks | Clock generation | Clock generation |

Overall setup failed at **−6.388 ns WNS**, −138.394 ns TNS and 36
failing endpoints. The worst path runs from USER1 DRCK to the renderer.
Other negative setup groups include USER2 DRCK and UPDATE into the
renderer, renderer into USER2 DRCK, and an asynchronous control group
into USER1. Both renderer/pixel directions passed setup and hold. The
vendor multi-corner timing report had **+0.050 ns WHS**, zero hold
violations and zero pulse-width violations. Vivado timed crossings
between independently sourced clocks under the supplied constraints.
It also flagged unknown CDC circuitry and missing synchronizer
properties. The crossings require endpoint-specific review before
any exception is assigned. OpenXC7's same/related-clock timing
acceptance has a different scope.

Vivado reported zero missing clocks and zero unconstrained internal
endpoints. Four input and 29 output delay constraints were absent,
so the report gives no external-interface signoff. The 5,872,999-byte
routed checkpoint SHA-256 is
`b1cf5bf7d6000a09afbdf3f6f6d22f9e2cb4ea6a1564816b3c7ec31225329f04`.
The setup failure kept this probe at the diagnostic checkpoint stage,
with no bitstream or board activity.

## Evidence and reproduction

Raw evidence is under
`~/.local/share/abc-company/fpga/evidence/raster-backend-benchmark-2026-12-03`.
It includes the build and artifact manifests, original and Vivado-staged
VHDL identities, attempts, phase logs, reports and host/guest samples. The
OpenXC7 attempt is `raster_engine_runtime_20261204_022132_09311a5e084e4014b20c3ac1f97de63a`.
Its retained manifest SHA-256 is
`eae81f8ddca6c5359414c063f8c6986e1a0437872af916c61a47523e67bd9e44`.
The guest-native Vivado manifest SHA-256 is
`9aa001cfe4a1be1f39f6d79161e6b5e79c78b15d92a9c582795000090cc2bba1`.

With the Podman environment provisioned, a clean worktree and a shared
capacity reservation, run the commands serially. Use the OpenXC7 attempt
directory printed by the build and a fresh output directory for Vivado.

```sh
./fpga build --target raster-engine
tools/fpgatool/.venv/bin/python projects/raster-engine/scripts/vivado-benchmark/run.py \
  "$openxc7_attempt" "$vivado_attempt" --batch-seconds 1800 --memory-gib 9 \
  --file-size-mib 512 --guest-native-workdir
```

The final software checks passed 50 tests in the pinned simulation
environment (16 Vivado adapter, nine raster target and 25 acceptance tests).
Python syntax, Tcl completeness and Git whitespace checks also passed.
The Podman VM is stopped with its original six vCPUs and 8 GiB RAM.
The capacity lease was released after the builds and tests stopped.
Final host availability was 72.06 GB. The shared evidence directory
occupies 1.50 GB of allocated storage.

Keep OpenXC7 as the production raster backend. Vivado remains a secondary
implementation and timing investigation. A production Vivado result
requires a returned routed checkpoint, complete STA coverage review,
memory and pin checks, and an authorized cold VGA and live scene/font
replacement trial on the exact packed artifact.
