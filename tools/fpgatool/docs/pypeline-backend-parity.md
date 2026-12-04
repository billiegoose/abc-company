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
   [Vivado setup and recovery procedure](../toolchain/vivado/README.md) covers
   provisioning the environment under the existing capacity policy.
3. Run setup and builds serially while the reservation is active. Both parity
   backends use the provisioned Nix environment.

```sh
./setup
./fpga build --target fpgatool/pypeline-parity-registers --backend openxc7
./fpga build --target fpgatool/pypeline-parity-registers --backend vivado
./fpga build --target fpgatool/pypeline-parity-auto --backend openxc7
./fpga build --target fpgatool/pypeline-parity-auto --backend vivado
```

Each `-vivado` recipe ID also selects Vivado directly. The direct-source
spelling below uses the same reviewed recipes and gates.

```sh
./fpga build tools/fpgatool/examples/pypeline_parity_auto.py --backend openxc7
./fpga build tools/fpgatool/examples/pypeline_parity_auto.py --backend vivado
```

For the existing paths, run `./fpga build --target fpgatool/blink --backend openxc7`,
`./fpga build --target fpgatool/blink --backend vivado`, and `./fpga test`.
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
the compiler's per-candidate scripts and backend reports. Read the
`.latency` pin-and-confirm transcript beside the reports, rather than
interpreting the final board report as compiler feedback.

Vivado's final report checks maximum and minimum delays and internal
constraint coverage. Indicator outputs have no clocked receiver.
OpenXC7's final gate verifies modeled setup and zero reported hold
violations with connected timing endpoints. The two reports have different
coverage. Both backends verify routed pins, resources and device identity.
See [OpenXC7 timing scope](openxc7-profiles.md) and the
[raster comparison](../../../docs/engineering/raster-backend-benchmark-2026-12-03.md).

The production raster build retains its qualified OpenXC7 constraints,
timing model and recipe. Promoting any Vivado raster candidate requires
its own setup, hold, pin and resource checks followed by authorized
physical qualification of that exact artifact.
