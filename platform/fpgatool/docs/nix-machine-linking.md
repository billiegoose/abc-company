# Conventional machine linking from independently mapped components

Task #67, 2026-12-08. Implementation-only qualification on the pinned OpenXC7 flow targeting the Basys 3 XC7A35T-1 CPG236. No attached hardware was accessed or programmed.

## Contract and graph

`nix/packages/machine.nix` consumes the evaluated machine plan and the generated integration manifest, RTL wrapper and XDC from `generateMachine`. Each selected component has its own elaboration, map, request and receipt, with no sibling implementation dependencies. The linker validates the component receipt and register bindings, primitive direction/width signatures, resource inventory, generated endpoint connections, unique drivers, pin assignments, clock rate and physical ownership restrictions. It produces a flat Yosys JSON top with namespaced component cells and named nets. Only machine-level IBUF/BUFG/OBUF cells are inserted; component logic is not resynthesized. The link receipt records the exact component artifact paths, hashes, cell identities and remapped register bindings. Local numeric net IDs are not stable physical identifiers.

The initial supported profile is deliberately narrow: the existing independently mapped XC7 register/LUT/carry primitive subset, one rising clock domain, no reset, observed outputs and typed point-to-point links, no component-specified physical placement groups, and the existing Basys 3 package. Unsupported primitives, interfaces, placement intents and device profiles fail closed. The full generated XDC is retained; pin and clock projections are separated to avoid duplicate clock constraints in the compatibility router. Acceptance uses the existing generic route checks and an additional exact comparison of placed PAD sites, package pins, I/O standard and port connectivity against the generated machine manifest and pinned package-pin database. The shared pack stage binds the accepted mapped/routed bundles and checks device identity.

This is **conventional full-device place and route**, not routed-checkpoint preservation, incremental physical placement, partial reconfiguration or the historical sequential additive experiment. Stable component synthesis artifacts do not imply stable BELs, routes, FASM or bitstream frames. The monolithic control instead synthesizes the selected RTL and generated wrapper together, then uses the same route, acceptance and packing stages. No changes to historical additive experiment sources or constraints are required.

## Reproduction

On the provisioned Linux Nix builder, under the shared capacity procedure:

```sh
nix build .#machine--abc--linked
nix build .#machine--abc--monolithic-control
nix build .#machine--abcreplacement--linked
nix build .#checks.x86_64-linux.machine-linking
```

The prefix names are `a`, `ab`, `abc` and `abcreplacement`. Each mode also exports `--mapped`, `--routed` and `--accepted` package stages. The matrix check independently replays linking, checks all eight stage chains and packed device identities, executes the historical 24-cycle oracle against mapped A/AB/ABC for each mode (named DUT connections, unchanged expected values), and runs a 64-cycle B-replacement oracle in each mode. Fourteen mutation cases reject invalid devices, ports, driver ownership, pins, bindings, placement intent, identity, constraints, missing/mismatched component receipts, resource claims and mapped driver collisions. Nix evaluation checks reuse and invalidation of the component and integration derivations. `blink-implementation` also passed after extending shared acceptance/packing.

## Observed results

All eight variants passed seed 1 at 100 MHz, zero modeled hold violations, complete sequential clock coverage, exact package pins and accepted device identity. Timing is from the pinned nextpnr model, not vendor signoff. The LUT column is reported router `SLICE_LUTX` usage, not the count of pre-route LUT primitives.

| Prefix | Linked Fmax MHz | Control Fmax MHz | FFs (both) | Routed LUTs (both) | Linked build log seconds | Control build log seconds |
|---|---:|---:|---:|---:|---:|---:|
| A | 532.481 | 557.414 | 4 | 9 | 9.380 | 15.542 |
| AB | 557.414 | 572.082 | 6 | 10 | 10.150 | 15.828 |
| ABC | 575.043 | 575.043 | 8 | 11 | 10.337 | 15.515 |
| ABC replacement | 532.481 | 572.738 | 8 | 10 | 16.320 | 15.556 |

The map/link builder also directly measures its own elapsed wall time (including its Yosys structural check or monolithic synthesis, and publication):

| Prefix | Linked map/link seconds | Monolithic mapping seconds |
|---|---:|---:|
| A | 0.425 | 5.683 |
| AB | 0.719 | 5.699 |
| ABC | 0.999 | 5.629 |
| ABC replacement | 1.016 | 5.653 |

These isolated stage timings exclude component synthesis, routing, acceptance and packing. The replacement's separately rebuilt B is included in the full build-log interval, not the link timer.

Build-log seconds are measured from host file creation to final modification of the adapter's build log, not a precisely instrumented CPU benchmark; they include Nix build overhead and any missing integration inputs, but exclude the separate adapter startup/protection phases. A/B/C were already mapped by task #66; the original three linked builds therefore represent cold integration over warm components, not a fresh toolchain or all-cold component build. A had some generated input derivations already realized by failed development attempts. The replacement is a genuinely cold B elaboration/map plus new integration: its build transcript shows only B's component stages rebuilt. Monolithic controls build no independent component stages. Task #66's prior cold four-component check (including its separate PipelineC inverter and test harness) took 57.358 build-log seconds; this is historical context, not an equivalent three-component comparison. No cache eviction was used to manufacture a cold run.

Fully warm ABC linked, replacement linked, and ABC monolithic adapter executions took respectively 18.823, 18.840 and 18.551 seconds end-to-end, including lease checks, container startup, closure and protection checks. All three were classified warm, with no build log or build container; they ran no synthesis, route or pack stage. This overhead should not be interpreted as hardware implementation time. The tiny fixture establishes dependency reuse and qualification, not a general speedup claim for large machines.

Original and replacement ABC use identical A and C artifact paths and component request/receipt/netlist hashes:

- A: `/nix/store/6apj6mc60ipbd3zyhw7a7d6xx6phjrlc-fpga-component-a-openxc7`
- C: `/nix/store/2yfajh75svzg8ym1aca491k456964ap5-fpga-component-c-openxc7`
- Original B: `/nix/store/zp7154d8z5bhjgldlm4883857n0yxi90-fpga-component-b-openxc7`
- Replacement B: `/nix/store/5fgnzy7xhzh80qc7s8aawbx4wcbklcfm-fpga-component-b-openxc7`

B replacement changes the second registered stage from inversion to identity and increments its interface identity version. A and C source projections, requests, elaboration and synthesis derivations are unchanged; integration and all downstream whole-device implementation derivations change. The unchanged A/C identities and component cell names are checked independently, not inferred from a visual comparison of the routed result.

## Retained evidence

Protected Nix adapter attempts are under `$HOME/.local/share/abc-company/fpga/evidence/nix/`. These contain the attempt/closure/cache records and, for cold operations, build logs. The matrix output `/nix/store/4ync6bprd802gxvhs98i3vslc9ppmj9i-fpga-machine-linking-check` contains `matrix.json` and `result.txt` in the provisioned guest store.

| Variant | Protected attempt ID |
|---|---|
| A linked | `84ed861bee9a49348faab2cc25647b96` |
| AB linked | `f86f96838755456f80d27ec3f0e0860b` |
| ABC linked | `ca1f41537f724f7781fdb9afc31413cf` |
| ABC replacement linked | `2f0a1c72dc75481ca31d3891dec8592f` |
| A control | `fe8d98beedee49edace2172d2b8d2cac` |
| AB control | `3aa9124e7c554909aec6681d000d43bd` |
| ABC control | `4c7bc9d2f31044c3a1660027b5120b66` |
| ABC replacement control | `0ed47aaf28f7480fadd9ea5297b451f9` |
| Matrix check | `88386f3af5ef4eafacf9011992baa776` |
| Warm ABC linked | `fa394baab2e542769c72b3ec59cd3021` |
| Warm replacement linked | `4a6f05e087394224833fea60a549e47a` |
| Warm ABC control | `cc4ae43d5c224cde90fc4967e1da7d71` |
| Blink regression | `fdfb38c02dd044ecb7db54aff26f00c6` |

The bitstreams are implementation-qualified only. Physical behavior, vendor timing signoff and strict preservation of routed checkpoints are outside this task.
