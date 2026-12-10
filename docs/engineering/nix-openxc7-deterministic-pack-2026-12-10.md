# Deterministic OpenXC7 packing (#77)

The conventional Nix OpenXC7 pack constructor now resolves `xc7frames2bit` through a pack-local wrapper around the pinned `libfaketime` 0.9.11. The wrapper sets `TZ=UTC` and `FAKETIME_DONT_FAKE_MONOTONIC=1` and invokes the original executable with `faketime -f '2000-01-01 00:00:00'`. Only that invocation sees the fixed wall clock. The packing receipt identifies the wrapper, library and timestamp policy. Neither the shared adapter nor the toolchain pins, upstream stage closures, Nix hashing semantics, historical artifacts or strict additive experiment are changed.

## Real Linux evidence

On x86_64-linux, `file` identified the pinned `/nix/store/fdpyfvqy1knxagrfx131bvjimlblxayz-prjxray-0.9.2/bin/xc7frames2bit` as a dynamically linked ELF PIE with interpreter `/nix/store/ias8xacs1h3jy7xgwi2awvim61k2ji6c-glibc-2.42-67/lib/ld-linux-x86-64.so.2`. The matching pinned `libfaketime` output `/nix/store/a5h9ki3v707d6flnp14f0qkxv0fj8jwr-libfaketime-0.9.11` was obtained from the signed Nix binary cache. Thirteen missing exact store paths (219,344 NAR bytes) were imported into the existing quota-enforced guest store and verified against host NAR hashes and sizes. Realization was network-disabled and capacity-monitored. No board was accessed.

Before/after derivation evaluation (baseline main `5f85242`):

| Blink stage | Derivation basename before | After |
| --- | --- | --- |
| Elaborate | `hc3019fhb36hdqkdncgg5cj980xdvl4z-fpga-elaborate-auto-pipelined.drv` | unchanged |
| Map | `y1jn9j1fz2c26c0449q4mrb4gl95y0dp-fpga-map-openxc7.drv` | unchanged |
| Route | `9k81d4m9nqs15rn46mmc2jbhlx5mkmqw-fpga-route-openxc7.drv` | unchanged |
| Accept | `k6s7dwfw985ryn8rm85qjr8w7kc2kmyb-fpga-accept-openxc7.drv` | unchanged |
| Pack | `9zq3bi4d35nwlak7s3hr617sqq2c3s1v-fpga-blink-bitstream.drv` | `hbqixs5x7yz6s7a6byyjb4lcd6c965wm-fpga-blink-bitstream.drv` |

The new `checks.x86_64-linux.pack-reproducibility` independently realizes the ordinary pack and a differently named pack derivation consuming the same mapped, routed and accepted artifacts. Protected attempt `b8fc98f722b8428f97cd02e3e22c10b2` passed, with both pack builders explicitly appearing in `build.log`. Existing elaboration, mapping and routing outputs were reused; the missing acceptance output was regenerated from the unchanged route. The check verifies equal complete directory inventories, file contents and executable bits, as well as bitstream identity and fixed-clock provenance. The existing independent end-to-end Blink comparator now also requires full bitstream equality.

| Output | Store basename |
| --- | --- |
| Normal pack | `hpkbhbyics95dv2581yqxqz5da4400pb-fpga-blink-bitstream` |
| Independent pack | `52s011p4vh73hbxhm060l2mfya9r98xi-fpga-blink-bitstream-independent-pack` |

Both full bitstreams are 2,192,113 bytes, SHA-256 `f3b0bd1133595ee1883c925487a25003e424cac3505ab6c59d99c1b9911f6de5`. The existing header evidence contains `2000/01/01` and `00:00:00`, and the configuration SHA-256 is `bcd7c88c59aa2cd498b58729bb4c3c248c4c87ce952aa9fca82649307976787f`. The complete published pack directories (including reports and receipts) have identical registered NAR hashes `sha256-zG2yxytkgoaYjO0vyPXffUZXwyaTH5ErOR57n63iZuA=` and NAR sizes 7,842,048 bytes.

Protected evidence: `$HOME/.local/share/abc-company/fpga/evidence/nix/b8fc98f722b8428f97cd02e3e22c10b2/`. Its `closure.log` SHA-256 is `fe3192e642817da486d22e28f0d058cae29f0bee33395d958b7d8cc258d28a8a`. This evidence is software-only, specific to the exact pinned x86_64-linux Blink route; it is not new physical qualification or a claim of cross-platform bitstream equality. The aarch64-linux check evaluates but was not realized here. Historical timestamp-different bitstreams and their physical evidence remain untouched.

The final check additionally asserts the fixed date and time in the existing header evidence, rejecting coincidental same-second packing. Protected attempt `4a0d1933e3c3473d8a02de90fc81a6fc` realized this strengthened check (`smi5b0amcg5fajw9rg3jk62z19m4vvdm-openxc7-pack-reproducibility-check.drv`) against the two existing independently realized pack outputs, again verifying equal registered NAR hashes. Its `closure.log` SHA-256 is `118c9cf1d07b6955b69336cb1403bdb80e8520d8320414ee060306b3107c6b99`. All five existing pack-publication unit tests passed; the new comparator also passed a positive case and rejected identical input paths, changed log bytes, changed executable mode and equal but noncanonical timestamps. The independent end-to-end check was strengthened but not separately realized in this task.
