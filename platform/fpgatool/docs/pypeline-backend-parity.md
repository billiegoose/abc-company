# Pypeline backend parity on Basys 3

The opt-in source recipes target the XC7A35T-1CPG236, the 100 MHz oscillator,
the 16 user LEDs and the four-digit seven-segment display. They are software
and implementation fixtures. Board qualification remains a separate procedure.

## Reproduce on the Intel MacBook

1. Acquire and measure the cooperative [build capacity lease](storage-retention.md)
   for this worktree before running setup or builds.
2. Start the existing x86-64 Podman machine and use its rootless connection.
   Confirm the local `localhost/abc-vivado-runtime:2024.2` image, read-only
   Vivado 2024.2 SquashFS and pinned Nix environment are available. The
   [Vivado setup and recovery procedure](../../../toolchains/fpgatool/toolchain/vivado/README.md) covers
   provisioning the environment under the existing capacity policy.
3. Run setup and builds serially while the reservation is active. Both parity
   backends use the provisioned Nix environment.

```sh
./setup
./fpga build --target tests/regression-suite/pypeline-parity-registers --backend openxc7
./fpga build --target tests/regression-suite/pypeline-parity-registers --backend vivado
./fpga build --target tests/regression-suite/pypeline-parity-auto --backend openxc7
./fpga build --target tests/regression-suite/pypeline-parity-auto --backend vivado
```

Each `-vivado` recipe ID also selects Vivado directly. The direct-source
spelling below uses the same reviewed recipes and gates.

```sh
./fpga build platform/fpgatool/examples/pypeline_parity_auto.py --backend openxc7
./fpga build platform/fpgatool/examples/pypeline_parity_auto.py --backend vivado
```

For the existing paths, run `./fpga build --target examples/blink --backend openxc7`,
`./fpga build --target examples/blink --backend vivado`, and `./fpga test`.
OpenXC7 is the default for Blink and the production raster recipe.
The native Vivado profile has a 100 MHz single-clock indicator pin contract.
Other devices, clocks and interfaces need their own reviewed recipes and
implementation checks. The CLI rejects a request for the raster Vivado backend
and an explicit `--comb` override of the parity sweep.

## Feature and timing coverage

| Feature | OpenXC7 | Vivado 2024.2 |
| --- | --- | --- |
| Explicit user registers | Common cycle-level GHDL fixture and final implementation. | Same fixture. The compiler writes Vivado VHDL in `--comb --no_synth` mode before board implementation. |
| `AUTO_PIPELINE(latency=2)` | Common cycle-level fixture for the fixed path. | Same fixture in the native Vivado sweep. |
| `AUTO_PIPELINE(start_latency=0, max_latency=6)` and `.latency` | Pypeline consumes nextpnr timing. The fixture checks the measured stage count, the datapath and the resized reference delay. | Pypeline invokes Vivado out of context and consumes its setup estimate. It re-elaborates and confirms the result using the same fixture. |
| `AUTO_COMB_AREA_OPT`, `AUTO_COMB_DELAY_OPT` | Common area/delay selection code and bit-level fixture. | Same selection code and bit-level fixture. The fixture does not set a quality-of-results threshold. |
| `AUTO_FSM(max_latency=12)` | The common fixture checks scheduled responses before the next request. | Same scheduled-response check. The fixture does not force another scheduling pass or test the `device_models` minimum-area flow. |
| `make_auto_pipeline_ram` and stream wrapper | The pin explicitly restricts its synthesis search to ECP5 Open Tools. | Artix-7 synthesis search is outside the pin's supported RAM scope. |
| `MULTI_CYCLE` and `AUTO_MULTI_CYCLE` | The pinned compiler rejects the backend when it would emit multicycle path constraints. | The pin can emit setup and hold XDC and use multicycle timing in its sweep. The indicator adapter refuses that handoff because these recipes have no reviewed exception or endpoint contract. |

The fixture exercises the underlying AUTO calls. The stream wrappers'
backpressure and credit behavior are outside this board profile.

For native Vivado elaboration, the pinned Nix environment and compiler
checkout are mounted read-only in the same offline Podman container as
Vivado. One characterization job at a time and a two-thread limit bound
Vivado's sweep resource use on the existing guest. The compiler uses
`--syn_tool vivado`. The separate board implementation consumes the exact
ordered VHDL closure the compiler wrote, applies the reviewed indicator XDC,
and independently checks the routed result before packing. Blink still
uses its original after-elaboration handoff.

The attempt directory printed by the CLI contains `build-manifest.json`,
`elaborate.log`, the final VHDL file list, `verify-rtl.log` and board
implementation evidence. The sweep also retains `pipelinec/top/sweep_history.json`,
the compiler's per-candidate scripts and backend reports. Qualification replay
checks the hashes of the transcript, history, measured candidate reports, and
final VHDL closure. It matches the reported frequencies and discovered latency
against the sweep history and the GHDL result.

Vivado's final report checks maximum and minimum delays and internal
constraint coverage. Indicator outputs have no clocked receiver.
OpenXC7's final gate verifies modeled setup and zero reported hold
violations with connected timing endpoints. The two reports have different
coverage. Both backends verify routed pins, resources and device identity.
OpenXC7 resolves each routed pad site through the pinned package pin data and
retains that table for replay. Its opt-in phases check storage headroom before
starting and monitor the capacity lease and free space while containers run.
See [OpenXC7 timing scope](openxc7-profiles.md) and the
[raster comparison](../../../docs/engineering/raster-backend-benchmark-2026-12-03.md).

The production raster build retains its qualified OpenXC7 constraints,
timing model and recipe. Promoting any Vivado raster candidate requires
its own setup, hold, pin and resource checks followed by authorized
physical qualification of that exact artifact.

## MacBook verification on December 4, 2026

The six clean attempts used ANANA source
`ee114c54f68ce8604831e5f82ae69ff3174758fc` and PipelineC
`b5a81c92f22ae613ffb1bfcad30db7410922f2c7`. Vivado used 2024.2 SW build
5239630 in the existing x86-64 Podman machine. Both fixed-register and both
timing-driven attempts passed the same 512-cycle GHDL fixture. Each verified
all 29 routed pins, fit the device, and reported zero hold violations.

| Backend | Sweep at zero added mix stages | Chosen mix latency | Confirmation | Final timing on the board profile |
| --- | ---: | ---: | ---: | --- |
| OpenXC7 | 70.25 MHz | 2 cycles | 146.86 MHz | 162.34 MHz modeled, zero reported hold violations |
| Vivado | 78.86 MHz | 1 cycle | 127.53 MHz | +1.896 ns setup, +0.155 ns hold |

Both builds re-elaborated the design from the initial zero-stage guess.
The fixture verified the changed latency in the main datapath and its explicit
reference delay. The independent fixed `AUTO_PIPELINE` stayed at two cycles,
and both builds scheduled the `AUTO_FSM` at three cycles. The area
optimizer selected mux factoring. The delay optimizer kept the original
candidate for this function.

Vivado's `pipelinec/top/vivado_7091307d.log` measured the first sweep
candidate, and `vivado_f800b5ad.log` measured the confirmation candidate.
The compiler's `elaborate.log` records the timing-driven decision to grow
the pipeline, re-elaboration, and the successful confirmation. The native
elaboration phase took about 1,041 seconds on Vivado and 190 seconds on
OpenXC7 for this fixture. Those figures include characterization and
confirmation and apply to these runs.

The host supervisor stopped during the Vivado sweep. The same bounded Podman
container continued and exited successfully. Recovery matched the attached
log prefix against the Podman console, verified the exit status and source
identity, then ran the standard RTL, implementation and packing functions.
The original manifest snapshot, full console, and exit status are retained
alongside the completed attempt.

Both Blink recipes rebuilt successfully. The retained-evidence verifier
recomputed implementation acceptance and checked the exact bitstream of
each of the six builds. The compact evidence copy is under
`~/.local/share/abc-company/fpga/evidence/pypeline-backend-parity-task46/`.
Its `summary.json` identifies the original attempt directories and the
SHA-256 of each manifest and bitstream. The swept manifests have SHA-256
`53a875b48de1854946462f6f9d5ae63ce70545346ec50ff6cb20b5610cc0b266`
(OpenXC7) and
`9ce5dfc040086b2832bb50fe07c9a4dd345f452cb4b2c0877a39f8c23f8142ed`
(Vivado).

The full `./fpga test` run passed 445 Python tests and 12 Node.js tests, with
five Darwin-only skips in the Linux container. All eight compression tests
passed separately on the MacBook, including those five cases.

## First review recheck

The review builds used clean source `956f698` and the same pinned compiler
and tools. Qualification replay verified the actual routed pad table and
the compiler evidence for both sweeps. Swapping LD0 and LD1 in a copy of the
OpenXC7 routed netlist failed with LD0 expected at U16 and routed to E19.
The check rejected the swap with the XDC LOCs still in place.

A live test of the first review supervisor removed its disposable Podman
container in 0.57 seconds after an injected lease-loss error.

The checksummed evidence for these review runs is in
`~/.local/share/abc-company/fpga/evidence/pypeline-backend-parity-task46/review1/`.
Its `summary.json` includes the exact package pin table identity and the
report and final RTL identities used to replay the builds.

For each backend, a disposable evidence copy with a missing or modified
confirmation report failed replay. A changed report with an updated hash
also failed when its frequency disagreed with the transcript and history.
The full `./fpga test` run passed 451 Python tests and 12 Node.js tests, with
five Darwin-only skips in Podman. All eight compression tests passed on
the MacBook, including those five cases.

## Review round 2

The round 2 builds used source `2e0921a` with the same compiler and tool
pins. Each parity phase checks host headroom and free guest container
storage before starting. A non-swappable 768 MiB guest tmpfs with 4,096
inodes backs the work directory, `/tmp` and the compiler's semaphore
directory, `/dev/shm`. The source, compiler, Nix store and container root
are read-only. The host caps each attached transcript at 16 MiB and
reserves space for the complete collection and filesystem overhead.
The common reservation is 976 MiB per phase. The supervisor checks the
capacity lease and host free space while the command runs. A live 2 MiB
test hit the shared tmpfs limit with writes split across all three
directories. A unit test capped a single 40 MiB console burst at its
32 MiB test limit.

Replay binds each backend report to its recorded candidate script and
requires a separate invocation after re-elaboration. In a disposable
Vivado evidence copy, pointing the confirmation at the previous candidate
failed replay even though the reports measured the same frequency.
Copying the preceding report over the confirmation and updating its hash
also failed because its command identified the preceding script.

All four compact review copies include every final VHDL input, the
checksummed backend evidence and the exact bitstream. Replay passed
directly from the copies under
`~/.local/share/abc-company/fpga/evidence/pypeline-backend-parity-task46/review2/`
using the matching repository source inputs. The four round 1 copies also
contain the complete final VHDL inputs and replayed at their recorded
source revision.

To replay a copy through the CLI, use its target ID and original attempt
directory name with `./fpga qualify --target ID --build-manifest PATH
--capacity-owner-sha256 "$lease"`. The [qualification procedure](qualification.md)
covers the lease and source requirements. The archive's `summary.json`
identifies each attempt and its evidence by SHA-256.

All four fresh builds passed the shared 512-cycle GHDL fixture and their
board implementation gates. OpenXC7 confirmed 146.86 MHz at two added
mix stages. Vivado confirmed 127.535 MHz at one added mix stage. Both
kept the fixed AUTO_PIPELINE path at two cycles. The four archived
attempts passed implementation replay using the supported qualification CLI.
The full `./fpga test` passed 453 Python tests and 12 Node.js tests, with
five Darwin-only Python skips in Podman. All eight compression tests
passed separately on macOS.

## What the migration demonstrated

The raster benchmark showed where Vivado may shorten iteration. On the
same Yosys-mapped input, EDIF export took about 18 seconds and the Vivado
implementation batch took 173 seconds. The accepted OpenXC7 nextpnr
wrapper took 541 seconds under its own timing model and execution
conditions. The EDIF probe and independent Vivado raster build both met
intra-clock timing at the display rates and reported zero hold failures.
Both failed overall setup on JTAG crossings. The independent Vivado
synthesis took about 805 seconds before implementation. On the smaller
Pypeline fixture, Vivado timing-driven elaboration took longer than
OpenXC7. [Raster benchmark](../../../docs/engineering/raster-backend-benchmark-2026-12-03.md)

Task #21 also tried incremental DCP reuse on a three-layer fixture.
Vivado fell back to the conventional flow after matching 71.43% of cells
and 68.42% of nets. The open iteration-speed question is whether a small
raster edit retains enough of the routed design for real checkpoint reuse
and improves elapsed time to an accepted result. A raster hybrid or native
Vivado candidate still requires endpoint-specific review of the JTAG
crossings before physical qualification.
