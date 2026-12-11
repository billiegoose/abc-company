# Check live typed target contracts and module composition.
{ lib, fpgaTargets ? import ../targets { lib = import ../lib { inherit lib; }; } }:
let
  api = import ../lib { inherit lib; };
  registry = fpgaTargets;
  blink = registry."examples/blink";
  sim = registry."tests/uart-text-capture";
  raster = registry."raster-engine/runtime";
  defaults = { board = lib.mkDefault "basys3"; kind = lib.mkDefault "board"; };
  clocks = { acceptance.clocks.board = 100.0; };
  specific = (removeAttrs blink [ "board" "kind" "schema" "acceptance" ]) // {
    acceptance = removeAttrs blink.acceptance [ "clocks" "max_hold_violations" "require_device_id" ];
  };
  modules = [ defaults clocks specific ];
  rejects = thunk: !(builtins.tryEval (builtins.deepSeq thunk true)).success;
  bad = module: rejects (api.evalTarget [ blink module ]);
  changed = attrs: api.evalTarget [ (blink // attrs) ];
in
# Independent contract assertions, not duplicate target definitions.
assert blink.design.entry == "tools/fpgatool/examples/blink.py";
assert blink.acceptance.clocks.board == 100.0;
assert blink.backend == "fpgatool-openxc7";
assert registry."examples/blink-vivado".design == blink.design;
assert registry."examples/blink-vivado".qualification == blink.qualification;
assert registry."examples/blink-vivado".physical == blink.physical;
assert sim.kind == "simulation";
assert raster.design.prepare.script == "projects/raster-engine/scripts/prepare_raster_engine.py";
assert api.resolveTarget registry "fpgatool/kitchen-sink-demo" == registry."fpgatool/kitchen-sink-composed";
assert api.resolveTarget registry "kitchen-sink-demo" == registry."fpgatool/kitchen-sink-composed";
assert !(registry ? "fpgatool/kitchen-sink-demo");
assert !(registry ? "fpgatool/kitchen-sink-monolithic");
assert rejects (api.resolveTarget registry "fpgatool/kitchen-sink-monolithic");
assert builtins.length (builtins.attrNames registry) == 21;
assert builtins.length (builtins.filter (r: r.kind == "board") (builtins.attrValues registry)) == 20;
assert rejects (api.evalTargets [ [ (blink // { aliases = [ sim.id ]; }) ] [ (sim // { aliases = [ blink.id ]; }) ] ]);
assert rejects (api.evalTargets [ [ (blink // { aliases = [ "fpgatool/old" ]; }) ] [ (sim // { aliases = [ "fpgatool/old" ]; }) ] ]);
assert api.evalTarget modules == blink;
assert api.evalTarget [ { imports = modules; } ] == blink;
assert api.evalTarget [ { imports = lib.reverseList modules; } ] == blink;
assert api.evalTarget [ { board = lib.mkDefault "other"; } blink ] == blink;
assert builtins.toJSON (api.evalTarget modules) == builtins.toJSON (api.evalTarget (lib.reverseList modules));
assert builtins.toJSON registry == builtins.toJSON (api.evalTargets (map (data: [ data ]) (lib.reverseList (builtins.attrValues registry))));
assert api.resolveTarget registry "raster-engine" == raster;
assert api.resolveTarget registry "examples/blink" == blink;
assert rejects (api.resolveTarget registry "missing");
assert (api.evalTarget [ (sim // { backend = "fpgatool-python"; }) ]).backend == "fpgatool-python";
assert bad { extra = true; };
assert rejects (changed { design = blink.design // { entry = "${./target-modules.nix}"; }; });
assert (changed { id = "tests/regression-suite/example"; }).id == "tests/regression-suite/example";
assert (changed { aliases = [ "tests/regression-suite/legacy" ]; }).aliases == [ "tests/regression-suite/legacy" ];
assert builtins.all (id: rejects (changed { inherit id; })) [ "tests//example" "tests/../example" "/tests/example" "tests/example/" "tests/Regression/example" "tests/regression--suite/example" ];
assert rejects (changed { schema = 2; });
assert bad { design.command = "execute"; };
assert bad { implementation.route.extra = 1; };
assert bad { implementation.bitstream = "different"; };
assert bad { design.inputs = blink.design.inputs; };
assert bad { acceptance.clocks.board = 101; };
assert rejects (changed { acceptance = blink.acceptance // { clocks.board = 0; }; });
assert rejects (changed { acceptance = blink.acceptance // { clocks."bad role" = 100; }; });
assert rejects (changed { backend = "unknown"; });
assert rejects (changed { backend = "fpgatool-hdl"; });
assert rejects (changed { aliases = [ "duplicate" "duplicate" ]; });
assert rejects (changed { design = blink.design // { prepare = { script = "prepare.py"; generated_entry = "out.py"; }; }; });
assert rejects (changed { physical.tests = [ (builtins.head blink.physical.tests) (builtins.head blink.physical.tests) ]; });
assert rejects (api.evalTargets [ [ blink ] [ blink ] ]);
assert rejects (api.evalTargets [ [ (blink // { aliases = [ "shared" ]; }) ] [ (sim // { aliases = [ "shared" ]; }) ] ]);
assert rejects (api.evalTarget [ (sim // { implementation = blink.implementation; }) ]);
registry
