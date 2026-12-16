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
    backend = "fpgatool-python";
    design = {
      entry = "platform/fpgatool/examples/blink.py";
      inputs = [ "platform/fpgatool/examples" ];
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
field names and nesting as [Recipe schema v1](target-recipes.md). Optional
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
It checks the semantic rules of the recipe contract, including filesystem confinement,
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
checks coverage of regular target registrations, validates every evaluated recipe,
and independently tests target-specific behavior, static Blink imports, semantic
rejection and nonexecution. It does not compare duplicate recipe definitions.
New registrations must be represented in the explicit Nix registry; missing
and additional IDs fail. The root flake exposes the combined software-only
check as `checks.<system>.target-modules`.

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

All 21 current targets use this registry. All CLI discovery and build commands evaluate the same
Nix definitions. The raster runtime is defined directly in `nix/targets/raster-engine/runtime/default.nix`; the kitchen-sink compatibility aliases select the composed machine.
Asgard remains an isolated backend.

Historical TOML and JSON target definitions were retired after migration.
Their original bytes remain available in Git history; historical build and
qualification receipts retain their original provenance without rewriting.

The existing Nix Blink derivations and their checks consume the evaluated
recipe. New acceptance and packing receipts bind the same immutable
`blink-recipe-v1.json` store file (the SHA-256 of its bytes, not of legacy TOML).
The input receipt records this file explicitly; packing rejects a mismatched
recipe digest. Older receipts and qualified artifacts retain their original
TOML hashes and are not rewritten. No fresh implementation or physical
qualification is implied by the registry check.

The five flash transport targets use self-contained authored `default.nix` modules under `nix/targets/examples/flash-memory/<variant>/`, with generated `_inputs.nix` lists. Target IDs are `examples/flash-<variant>`. There is no separate flash defaults module or compatibility projection.

## Host CLI (Nix only)

All named FPGA builds use the typed Nix registry. OpenXC7 and Vivado are
explicit implementation backends, not alternative build architectures.
Listing and description use the locally provisioned pinned Nix library;
they do not instantiate derivations, fetch inputs, prepare designs, start
containers or touch hardware. `targets --check` additionally compares the
Git-backed flake projection; `targets --json` emits the typed projection.

```sh
./fpga targets
./fpga targets --check --json
./fpga describe raster-engine
./fpga build --target examples/blink
./fpga build --target examples/blink --backend vivado
./fpga build-prod --target examples/blink --capacity-owner-sha256 "$OWNER" --peak-bytes "$PEAK"
./fpga qualify --target examples/blink --build-manifest "$MANIFEST"
```

The former `--engine` option is unsupported, regardless of its value. Named
release builds require clean tracked inputs; `build` refreshes generated
source lists, while `build-prod` checks them without modification. Builds use
the shared capacity guard or an explicit admitted capacity lease. The local
private Vivado receipt and installation remain required for Vivado targets.
The host attempt retains the evaluated projection, stage derivations and
outputs, execution receipts, immutable bundle exports, replayed acceptance
and device-checked bitstream digest. Software qualification consumes exact
Nix build evidence, never an implicit latest bitstream. Historical evidence
is retained and replayable at its original source revision. Physical results
are separate from implementation acceptance.

## Task #74 registry authority

All current canonical registrations have explicit `nix/targets/<owner>/<target>/default.nix` (with explicit grouping for flash and VGA)
entrypoints. All CLI commands use one evaluated registry, and live
manifest recipe identities hash the canonical JSON projection. Historical
TOML/JSON target definitions have been removed from the current checkout;
their original bytes remain available at their recorded Git revisions.
Replay historical evidence at the recorded source revision rather than
rebinding it to a new projection digest. Intentional future recipe changes
require only the Nix definitions and any affected behavioral contract tests
to be updated. No migration-comparison fixtures remain. See [#74 closeout](nix-consolidation-74.md).
