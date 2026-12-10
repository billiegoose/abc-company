# Typed FPGA target modules — projection v1

The ordinary Nix API in `nix/lib` is independent of flake packages and
uses the pinned nixpkgs `lib.evalModules`. It is exported through the root
flake's `lib`, with the option declaration also exported as
`fpgaModules.target`. This layer describes intent only; it never builds a
design, provisions a toolchain or grants hardware access.

```nix
let
  fpga = import ./nix/lib { inherit lib; }; # pinned nixpkgs lib
  common = { board = lib.mkDefault "basys3"; };
  target = { imports = [ common ];
    id = "fpgatool/example";
    kind = "simulation";
    class = "candidate";
    backend = "fpgatool-python";
    design = {
      entry = "tools/fpgatool/examples/blink.py";
      inputs = [ "tools/fpgatool/examples" ];
    };
    qualification.checks = [];
  };
  registry = fpga.evalTargets [ [ target ] ];
in builtins.toJSON (fpga.resolveTarget registry "fpgatool/example")
```

This example is a schema illustration, not a registered or qualified target.
`evalTarget` takes one list of explicitly selected modules. `evalTargets`
takes a list of such groups and returns an attribute set keyed by canonical
ID. `resolveTarget` selects exactly one target by ID or unqualified alias;
unknown or duplicate names fail. No recursive module discovery occurs.

## Composition

Use imports for reusable defaults and disjoint fields. Normal Nix scalar
conflicts fail, while an explicit `lib.mkDefault` permits a more specific
normal-priority definition. Clock roles can be defined independently, but
conflicting definitions of a role fail. Lists are single-definition values,
including source inputs, aliases, ordered transforms, fixtures, checks and
physical tests: implicit list concatenation is rejected. Construct a list
explicitly when its composition is intended. All resolved equivalent module
orders produce identical JSON; list order is retained as declared, not sorted
or inferred. The module system is for reviewed, trusted repository code;
priority overrides such as `mkForce` are not a security boundary and must not
be used to bypass the recipe contract. The final projection still requires
shared validation.

## JSON and validation

`evalTarget` returns a fully forced JSON-compatible attribute set. Serialize
it with `builtins.toJSON`. Each object contains `schema = 1` and the same
field names and nesting as [TOML recipe schema v1](target-recipes.md). Optional
module values of `null` are omitted, preserving the distinction between
absent options and explicit empty lists or false values (notably for Vivado
and BRAM buffering). The board acceptance defaults are zero hold violations
and mandatory device identity. Other optional values retain absence and the
shared validator supplies its existing effective defaults. Registry JSON is
an object keyed by canonical ID, with each recipe independently versioned.
Object keys are serialized deterministically; array order is preserved. No
absolute worktree paths, store dependencies, derivations, commands or results
belong in the projection. Paths are repository-relative strings, not Nix paths.

The Nix layer checks option names/types, target identity syntax, kind/backend
compatibility, required board tables, direct/prepared design exclusivity,
clock role syntax/frequency and registry name uniqueness. The existing Python
`recipes.validate_recipe(data, path, workspace, owner, name, owner_root)` is the
mandatory shared admission boundary for a decoded projection before host use.
It checks the same semantic rules as TOML, including filesystem confinement,
owner/name identity, board profile compatibility, backend-specific option
combinations, ordered transforms, parity and raster requirements, physical
operation ranges and all other existing gates. The caller supplies provenance
and owner/name independently of the projected object. Evaluation alone is not
proof of source existence or semantic admission. Qualification declarations
are not qualification evidence or authorization. The Python validator and Nix
evaluator never import or invoke preparation or physical adapters.

## Checks and rollout

`nix/checks/target-modules.nix` exercises explicit composition, determinism and
negative cases using the actual exported registry. `verify-target-modules.py`
compares its complete ID set against host discovery and checks every field
against each original TOML or generated JSON reference, including omitted
options, list order, qualification instructions and physical operations. It
also checks that the same host validator yields identical immutable recipes
and exercises semantic rejection and nonexecution. New registrations must be
represented in the explicit Nix registry; missing and additional IDs fail. The
root flake exposes the combined software-only check as
`checks.<system>.target-modules`.

For host-only testing without realizing a derivation, set `NIXPKGS` to the
local copy of the pinned nixpkgs source, then run from the repository root:

```sh
projection=$(mktemp)
nix-instantiate --eval --strict --json --expr \
  "import ./nix/checks/target-modules.nix { lib = import $NIXPKGS/lib; }" \
  > "$projection"
python3 nix/checks/verify-target-modules.py "$PWD" "$projection" -v
rm -f "$projection"
```

The root flake now exports `fpgaTargets` from the ordinary, explicit registry
in `nix/targets/default.nix`. Inspect it without building or configuring hardware:

```sh
nix eval --json .#fpgaTargets
nix eval --json '.#fpgaTargets."fpgatool/kitchen-sink-composed"'
```

The peripheral and parity definitions cover eleven targets: Blink (OpenXC7 and Vivado),
LED chaser, UART echo, mouse, monolithic kitchen sink, fault reporter, and
both synthesis modes of the parity fixture on both backends. The shared
Basys 3 and candidate modules preserve board-clock and qualification defaults.
Only the explicitly seeded OpenXC7 candidates import the seed-1/pinned-timing
module; parity and Vivado keep their original omitted options. Parity keeps
its matching `implementation.verify` mode and exact GHDL fixture. The kitchen
sink continues to select `examples/kitchen_sink_demo.py` under its original
canonical ID; no composed-machine alias is introduced here.

The video and raster migration adds ten definitions: four VGA bar patterns,
four UART font variants, the project-owned raster runtime and the UART HDL
capture. The VGA family keeps the 480p 100 MHz board clock separate from the
40, 74.25 and 148.5 MHz pixel clocks of the other modes. The UART family
preserves legacy versus RFV2 timing, the packed variant's seed 2, the two
RFV2 JTAG clocks, the exact font fixture and distinct glyph observations.
The raster runtime module lives in `projects/raster-engine/fpga-targets/runtime/module.nix`;
it preserves preparation, generated entry, seed 4, corrected timing, fixed
elaboration, ordered transforms, exact padding, all four clock roles and
both human-observed qualification transitions including separate flash-write
authorization. `module.nix` avoids the host discovery marker `target.nix`
while its original TOML is retained as a historical comparison input. The HDL capture
has no implementation, acceptance or physical tables.

The starting `main` revision `7c6d012` registered 21 targets, all covered by
these two migrations. The five flash transports being registered in task #14
are separately authored as typed Nix modules on that task's branch, not part
of this starting registry; when integrated, include their module groups in
the common registry and run the full discovery comparison. The other two
UART capture entrypoints and filesystem probes in the source inventory are
not yet registered recipes; this migration does not invent new qualification
contracts. Asgard has no registered shared FPGA target and remains an
explicitly isolated backend with its own compiler pins and historical records
under `toolchains/asgard/` and `projects/asgard/`. Its backend is not replaced
by these modules. Raster editor and font development environments remain
outside the FPGA migration.

Nix definitions are the maintained source for these migrated targets. The
unchanged TOML files are read-only migration references. Since #74, both host
CLI engines obtain named target intent from the explicit Nix registry. Do not
edit historical definitions or regenerate Nix from TOML at evaluation time. Host
dispatch integration remains a subsequent task.

The existing Nix Blink derivations and their checks consume the evaluated
recipe. New acceptance and packing receipts bind the same immutable
`blink-recipe-v1.json` store file (the SHA-256 of its bytes, not of legacy TOML).
The input receipt records this file explicitly; packing rejects a mismatched
recipe digest. Older receipts and qualified artifacts retain their original
TOML hashes and are not rewritten. No fresh implementation or physical
qualification is implied by the registry check.

The five flash transport targets use authored `target.nix` modules and checked generated `target.json` compatibility projections in their existing owner/name directories. Their shared defaults live in `nix/targets/flash/common.nix`. They participate in the full explicit `fpgaTargets` registry and exact-field comparison; both CLI engines evaluate the same authored Nix registry.

## Opt-in host CLI migration (#60)

The default engine remains `legacy`. The explicit Nix registry uses the
locally provisioned nixpkgs library identified by the root lock NAR hash,
ordinary Nix module evaluation, and the shared Python validator. It requires
the shared semantic validator and regular per-target Nix registration. Historical
TOML and typed JSON projections are not required for live discovery. Listing and
description do not instantiate derivations, fetch inputs, prepare designs,
start a container, write Python bytecode caches, or touch the FPGA.

```sh
./fpga targets --engine nix
./fpga describe raster-engine --engine nix
./fpga build --engine nix --target fpgatool/blink \
  --capacity-owner-sha256 "$OWNER" --peak-bytes "$PEAK"
./fpga qualify --target fpgatool/blink --build-manifest "$MANIFEST" \
  --capacity-owner-sha256 "$OWNER"
```

Basys 3 OpenXC7 Blink and raster runtime have Nix package graphs. Raster runtime
adds explicit preparation and a bounded larger execution profile; its cold
realization, implementation acceptance and behavioral software qualification
have passed independent replay. Physical qualification remains pending. See
[nix-raster-runtime.md](nix-raster-runtime.md). Other Nix named builds fail
explicitly; their legacy commands remain available.
The Nix build requires a clean tracked checkout and an operator-held capacity
lease for that checkout. As required by the #53 adapter, instantiate/import
the exact evaluated Linux derivation into the existing guest store under a
separately admitted procedure before invocation; missing inputs fail closed.
The CLI never fetches, provisions, imports or silently substitutes another
build. The host attempt retains the evaluated projection, stage derivation
and output paths, execution/closure receipt, immutable stage bundle exports,
replayed route acceptance and device-checked bitstream digest. One Nix admission spans realization, evidence export and publication without
resetting the operation or lease high-water marks. Both peak and retained
growth allowances apply to the copied bundles, execution receipts, filesystem
allocation overhead, and final publication; diagnostic and manifest margins
remain reserved. The published host bitstream is usable
with the existing explicit programming commands; no programming occurs during
build or software qualification. Store paths are ordinary cache entries unless
separately protected according to the existing retention policy.

Qualification can also select `--engine nix --peak-bytes "$PEAK"` for a new
Blink implementation, or replay an explicitly supplied Nix build manifest
using the existing qualification path. Physical and software/HDL results are
separate from implementation acceptance.

## Task #74 registry authority

All 27 canonical registrations have explicit owner-local `target.nix`
entrypoints. Both CLI engine spellings use one evaluated registry, and live
manifest recipe identities hash the canonical JSON projection. The legacy
engine still selects the previous implementation execution path where
applicable; it does not select an alternative recipe definition. Historical
TOML/JSON files and their original byte hashes remain unchanged. Replay
historical evidence at the recorded source revision rather than rebinding it
to a new projection digest. The migration comparison test enumerates the
standalone UART source closure substitution; intentional future recipe changes
require an explicit reviewed migration-comparison update, not edits to frozen
references. See [#74 closeout](nix-consolidation-74.md).
