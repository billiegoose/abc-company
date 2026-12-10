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

All 27 current targets use this registry. Both CLI engines evaluate the same
Nix definitions. The raster runtime is defined directly in `nix/targets/raster-engine/runtime.nix`; the kitchen-sink compatibility aliases select the composed machine.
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
./fpga build --engine nix --target examples/blink \
  --capacity-owner-sha256 "$OWNER" --peak-bytes "$PEAK"
./fpga qualify --target examples/blink --build-manifest "$MANIFEST" \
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

All 27 canonical registrations have explicit `nix/targets/<owner>/<target>.nix`
entrypoints. Both CLI engine spellings use one evaluated registry, and live
manifest recipe identities hash the canonical JSON projection. The legacy
engine still selects the previous implementation execution path where
applicable; it does not select an alternative recipe definition. Historical
TOML/JSON target definitions have been removed from the current checkout;
their original bytes remain available at their recorded Git revisions.
Replay historical evidence at the recorded source revision rather than
rebinding it to a new projection digest. Intentional future recipe changes
require only the Nix definitions and any affected behavioral contract tests
to be updated. No migration-comparison fixtures remain. See [#74 closeout](nix-consolidation-74.md).
