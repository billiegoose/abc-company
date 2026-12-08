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

`nix/checks/target-modules.nix` evaluates representative current TOML data as
modules to check exact v1 projection equivalence, explicit composition,
determinism and negative cases. `verify-target-modules.py` checks that the
actual JSON is accepted by the same host validator and yields the same
immutable recipes, and exercises semantic rejection and nonexecution. The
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

Legacy targets retain their TOML definitions. The five flash transport targets
are now authored as typed `target.nix` modules in their existing owner/name
directories, sharing `nix/targets/flash/common.nix` and registered explicitly
under the root flake's `fpgaTargets`. Their generated, checked-in `target.json`
files are compatibility projections, not independent recipe sources. The
legacy CLI reads only data, never evaluates Nix during discovery, and rejects
missing, ambiguous, malformed or symlinked typed definitions. Build identity
includes both the projection and its Nix source closure. The combined Nix
check rejects projection drift and validates the evaluated modules through
the same Python admission boundary. This transition does not grant hardware
access or move the physical qualification into Nix.

To regenerate the compatibility projections after an intentional module edit,
from the repository root run (using the pinned nixpkgs source):

```sh
nix-instantiate --eval --strict --json --expr \
  "import ./nix/targets/flash { lib = import $NIXPKGS/lib; }" \
  > /tmp/fpga-flash-targets.json
python3 -c 'import json,pathlib; d=json.load(open("/tmp/fpga-flash-targets.json")); [(pathlib.Path("tools/fpgatool/targets")/k.split("/")[1]/"target.json").write_text(json.dumps(v,sort_keys=True,indent=2)+"\n") for k,v in d.items()]'
```

Commit source and generated projections together and run the combined check.
