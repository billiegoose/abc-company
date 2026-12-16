# Direct sources and explicit Nix development recipes

Registered source commands select the same canonical Nix graph as named builds:

```sh
./fpga build platform/fpgatool/examples/blink.py
./fpga build platform/fpgatool/examples/blink.py --backend vivado
./fpga build --target examples/blink --backend vivado
./fpga build platform/fpgatool/examples/pypeline_parity_registers.py --comb
```

The backend-specific Blink and parity recipes remain authoritative. Unsupported
backend/board combinations and `--comb` on an automatic-pipelined recipe fail.
`--comb` requires explicit registers; it never overrides a registered recipe.
Named and registered-source builds require clean tracked inputs and publish the
usual immutable attempt manifest. `build` refreshes generated source lists;
`build-prod` checks them without modifying files. Nix is the only build
architecture. Both former `--engine` spellings are rejected.
The composed kitchen-sink aliases are unchanged. The retired monolithic
`examples/kitchen_sink_demo.py` cannot be built through a direct source or a
development recipe; its historical source remains available in Git and its evidence remains preserved.

## An unregistered experiment

Use a repository-local Nix module. No permanent target registration is needed.
The two small examples under `platform/fpgatool/experiments/nix-development/`
demonstrate both synthesis modes:

```sh
./fpga build platform/fpgatool/experiments/nix-development/automatic.py \
  --recipe platform/fpgatool/experiments/nix-development/automatic.nix
./fpga build platform/fpgatool/experiments/nix-development/registers.py --comb \
  --recipe platform/fpgatool/experiments/nix-development/registers.nix
```

A minimal module declares board, backend, source closure, synthesis, bitstream
name and required clock roles. For example:

```nix
{
  board = "basys3";
  backend = "fpgatool-openxc7";
  design = import ./design-inputs.nix;
  implementation = {
    synthesis = "explicit-registers";
    fixed_elaboration = true;  # optional: skip characterization for fixed cuts
    bitstream = "my-experiment";
    route.seed = 2;
    timing_model = "pinned-default";
  };
  acceptance.clocks.board = 100.0;
}
```

Generate `design-inputs.nix` using the existing static import-closure tool from
the repository root, with the script's directory as its import root:

```sh
python3 platform/fpgatool/python_source_closure.py platform/fpgatool/examples \
  blink.py --external pypeline --external fractions \
  --external os --external re --external pathlib --nix-design > design-inputs.nix
```

Move the resulting declaration next to the module and review it. Add any
non-Python assets or dynamically chosen dependencies explicitly; the discovery
tool rejects unresolved imports and dynamic imports rather than running code.
Imports supplied by the pinned compiler must be explicitly identified as
external. For sources outside `examples`, include shared board/hardware modules
in the declared closure as the fixture recipes demonstrate. Do not list entire
source directories. The common source selector accepts only regular declared
files, includes the selected board's constraints, and rejects symlink traversal.

Use `git add -N` (or stage normally) for **every** new module, source, closure
list and asset before building. The executor freezes the current tracked Git
snapshot, including edits, and checks that its evaluated recipe still matches
the requested source, board, backend and synthesis. Source files and modules can live anywhere in the repository.

The same typed target evaluator validates development intent, with empty
physical tests and qualification checks as defaults. These defaults claim no
physical qualification. Only direct OpenXC7 entry sources are supported here;
private Vivado development needs an explicit reviewed registered recipe.
Prepared sources must first be made explicit tracked inputs, rather than
executing a preparation script on the host during Nix evaluation.

## Stages, options and evidence

Append `--stage elaborate`, `map`, `route`, `accept` or `pack` (default).
`--seconds N` (2–3600, default 900) and `--profile raster` select the existing
bounded deadline and larger-memory execution profile for development builds. Changes
to the seed reuse elaboration and mapping. The recipe accepts the existing typed
`timing_model` values and ordered `transforms`, BRAM `padding`,
`buffer_parity`, `fixed_elaboration`, clock roles and acceptance checks. Do not
replace the RFV2 corrected model, seed or reviewed transform order with defaults.
Constraints, compiler pins and device selection come from the same canonical
board and compiler inputs as named builds. Unrecognized options fail evaluation.

`fpgaDevelopment.x86_64-linux { modules = [ ./experiment.nix ]; }` also exposes
`recipe`, `elaborate`, `map`, `route`, `accept`, and `pack` for ordinary Nix use or
an explicit flake package. The CLI calls that function through the existing
bounded offline Linux executor. All stages use `openxc7-target.nix`; there is no
second compiler orchestrator, registry, or legacy-script wrapper.

Each invocation prints a developer directory with `developer.json`, exact
source/derivation/output identities, execution receipt and verified host NAR
exports. A packed output contains the exact `.bit`, recipe, stage inputs and
implementation acceptance evidence. These are development artifacts, not a
named release qualification manifest. The standard interactive interface
`./fpga build .#packages.x86_64-linux.NAME` remains unchanged.

`./fpga run SOURCE [--recipe FILE]` builds first, then passes that exact bitstream
to the existing APPLEPIE-protected **volatile** loader. Build failure prevents
loading. Compilation grants no hardware lease, camera permission or flash
write authority. `load` and `program` remain separate commands.

The [T11 caller inventory](nix-t11-command-inventory.md) is historical. Current experimental workflows are described in the [target catalog](../../../docs/targets.md); retired board producers are not supported.
