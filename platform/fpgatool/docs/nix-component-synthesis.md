# Independently synthesized hardware components

Task #66 extends the maintained registered component contract with an independent OpenXC7 synthesis view. It does not replace the whole-machine implementation flow or establish physical qualification.

## Build graph and consumption

`nix/packages/component.nix` accepts a component, named view, backend, device part and parameter overrides. The four published fixture packages are `component--fixture-a`, `component--fixture-b`, `component--fixture-c` and `component--registered-inverter`. Each has a separate `.elaboration` derivation and `.request` file. The reusable Pypeline function is in `nix/hardware/registered-inverter/component.py`; its standalone entry is separate from the function and contains no board integration.

The elaboration stage selects only the ordered declared source files, verifies their SHA-256 values, elaborates the HDL or Pypeline entry, flattens and validates the untechnology-mapped netlist, and publishes `coarse.json` and `receipt.json`. Pypeline uses the pinned fixed-only compiler and GHDL/Yosys import; no added automatic pipeline latency is requested. The mapping stage validates that receipt against the independently supplied request and hashes the coarse netlist before mapping with `synth_xilinx -flatten -abc9 -family xc7 -noiopad -noclkbuf`. It publishes `netlist.json` and `receipt.json`. The mapped receipt records the source and coarse-netlist hashes, exact interface and register contract, component identity, selected view, effective parameters, part, backend, compiler store identities, synthesis profile, mapped-netlist SHA-256 and primitive counts.

A consumer must supply its own expected request, not reconstruct intent from the candidate artifact. Use `python3 nix/packages/component-netlist.py verify REQUEST_JSON ARTIFACT_DIRECTORY`. A mismatch in the backend, part, component identity, interface, sources, parameters or compiler identity fails admission, as does a changed netlist digest. The artifact is a backend-native Yosys JSON view, not a portable interchangeable checkpoint. Vivado DCP synthesis and consumption are explicitly unsupported by this adapter; no proprietary tool is imported or executed. The machine linking phase is subsequent work.

Only the single rising-edge clock, no-reset, power-up initialized, registered sample/vector subset is admitted. The structure gate verifies exact external ports, directly captured inputs, directly registered outputs, individual named register widths, clocks, initialization and disjoint exhaustive sequential-state bindings, and a conservative allowed cell set. The mapped gate independently resolves those same declared registers to distinct FDRE bits and checks direct capture and launch connections again. Both receipts include the stage-local registerBindings map; numeric net IDs are local to each netlist and are not compared across stages. It rejects unsupported state and board-specific global primitives. The mapped fixture check exercises actual XC7 primitive models, including initialization, pre-edge output stability and registered cycle behavior. It is not general functional equivalence proof for arbitrary hardware components. RTL parameter overrides currently support integers/booleans; Pypeline parameter overrides are not supported.

## Repeatable qualification

Evaluate the Linux derivations offline, then transfer only missing exact inputs and realize them in the existing project-quota store using the shared capacity admission procedure and `platform/fpgatool/nix_execution.py` (see the Blink implementation qualification records). Do not realize a cold build outside that policy.

```sh
nix eval --offline --raw .#packages.x86_64-linux.component--fixture-a.elaboration.drvPath
nix eval --offline --raw .#packages.x86_64-linux.component--fixture-a.drvPath
nix eval --offline --raw .#checks.x86_64-linux.component-synthesis.drvPath
```

The check realizes all eight stage outputs, validates independently supplied requests, rejects incompatible backend/device/identity/interface/parameter/source/compiler identities and corrupted netlist bytes, and simulates 64 cycles for all four components. Evaluation also rejects unsupported backend and multi-clock requests. The check output contains references to all eight immutable stage outputs so their closures remain protected.

For source-local invalidation, copy the three fixture RTL files into a private scratch root preserving repository-relative paths. Evaluate the elaboration and mapping `drvPath` of each package with `.override { root = scratchRoot; }`; modify only B's `~sampled` expression to `sampled`, then reevaluate. A and C must retain both paths; B must change both paths. This measures cache-key invalidation, not correctness of the deliberately changed function.

## Initial qualification (profile v1) — 2026-12-08

Cold protected attempt `3483a4e07c504f16bbad195d91fb2aef` and warm protected attempt `6edf15c4c0b14b4d837d4daab4370508` reside in `~/.local/share/abc-company/fpga/evidence/nix/`. Both passed with verified container cleanup and the same complete closure digest `252debf117e1de5df2251812ca556c604d5d4f26bf41042506b778840b8abc9e`. The cold attempt realized four request files, four elaborations, four mappings and the check. The warm attempt skipped the build phase. The check output is `/nix/store/vs8v8sifxr9rz8dvgy7yyid43x24nlgw-fpga-component-synthesis-check`; `component-paths.txt` lists all stage outputs.

| Component | Elaboration store-path prefix | Mapped store-path prefix | Mapped primitive counts |
| --- | --- | --- | --- |
| A | pjhizi4d78p9gaxqz20hicvcx3dfydpv | 26a8cz5hvg8xg9z4mw7hk33vi7hdk9w2 | 4 FDRE, 1 CARRY4, 1 INV |
| B | jiqrdxbcfg23b93ck4xkwc7zxswibjpx | aby461qhpizwzb6v14xhimn5gm7gkph5 | 2 FDRE, 1 INV |
| C | 4cp26847zjapqmllq12dqi0ym9hvzi8s | jypf33g9m3nsjd8njwyqndh1cc5ww1gr | 2 FDRE, 1 INV |
| Pypeline inverter | bfxa7knh6j57hmpmxail23j1m00cyc27 | y0dfxi3jz0wi85irac93kli4pb5mgziv | 2 FDRE, 1 INV |

The B-only byte mutation independently changed both B derivation paths and neither A nor C path; the before/after paths are recorded in the cold attempt's `cache-invalidation.json`. The existing historical RTL oracle and 25 generation assertions passed; the historical fixture itself was unchanged. Storage admission charged 84,987,379,712 bytes of existing allocation, with 37,146,816,512 bytes available and an 8,000,000,000-byte lease. Only 19 missing exact store inputs (67,136 export bytes) were transferred. The cold and warm runs used the existing pinned image and quota, with 6 GB operation reservations.

## Limits of the evidence

The declared 100 MHz clock is interface intent, not achieved Fmax. There is no placement, routing, intercomponent timing, physical pin audit, hold/setup qualification, or programmed bitstream. Primitive counts are synthesis estimates for independent views, not additive placed utilization: packing, boundary connections, routing and optimization can change physical costs. The two-register Pypeline inverter is a small reusable demonstration, not migration of a production peripheral. No board checkout, flash access, or Vivado execution occurred.

## Review round 1 qualification (profile v2)

The stricter `xc7-ooc-no-iopad-no-clkbuf-v2` profile supersedes the original artifact admission contract. Verilog register names resolve to exact net names; for Pypeline, an otherwise unresolved name must resolve to a unique GHDL hierarchical source-register leaf. Ambiguous or missing names fail closed. Initialization is checked per bit, including initialization attributes carried by aliases in coarse RTL and actual FDRE INIT parameters after mapping. Every actual sequential bit must belong to exactly one declared register. Shared primary-port nets, duplicate register bindings, direct-input bypass and mismatched launch registers are rejected. Optimizer-induced state merging is rejected rather than repaired or silently accepted. The consumer revalidates the mapped register correspondence against its independently supplied request and receipt.

The protected cold attempt `7cd1bd71f8d74e3a9054b53bdc1335ce` and warm attempt `01fbb1531343496c8843dfb0a519a2c3` passed. The v2 check output is `/nix/store/0h4vw6d69mcncivl4pm99h5qzmirx7hw-fpga-component-synthesis-check`; its `component-paths.txt` identifies the eight superseding stage outputs. Closure SHA-256: `506794adbcd6e4a0d6f90f9cf8a1184cc678cfc8781580ad2f42dec415cf8dfd`.

New regressions reject missing/wrong internal initialization, nonexistent named registers, wrong widths and clocks, aliased declared registers and primary outputs, missing launch state, incorrect mapped initialization and lost direct capture. An actual Yosys synthesis of a valid three-register coarse design merges two identical launch registers; the mapped gate rejects that result. All four maintained components pass the tightened coarse and mapped gates and the existing 64-cycle mapped simulation. The B-only source mutation again invalidates exactly B's two derivations. No placement, routing, Vivado or board operations were performed.

See [conventional machine linking](nix-machine-linking.md) for the independently mapped component integration and qualification flow.
