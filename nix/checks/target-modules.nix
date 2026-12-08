# Legacy TOML is the equivalence oracle, not a second maintained definition.
{ lib }:
let
  api = import ../lib { inherit lib; };
  read = path: builtins.fromTOML (builtins.readFile path);
  migrated = import ../targets { lib = api; };
  paths = map (name: ../../tools/fpgatool/targets + "/${name}/target.toml") [
    "blink" "blink-vivado" "pypeline-parity-auto" "pypeline-parity-registers"
    "pypeline-parity-auto-vivado" "pypeline-parity-registers-vivado"
    "led-chaser" "uart-echo" "mouse-demo" "kitchen-sink-demo" "fault-reporter-demo"
  ] ++ [ ../../tools/fpgatool/targets/uart-text-capture/target.toml ../../projects/raster-engine/fpga-targets/runtime/target.toml ];
  raw = map read paths;
  blink = builtins.head raw;
  sim = read ../../tools/fpgatool/targets/uart-text-capture/target.toml;
  raster = read ../../projects/raster-engine/fpga-targets/runtime/target.toml;
  defaults = { board = lib.mkDefault "basys3"; kind = lib.mkDefault "board"; };
  clocks = { acceptance.clocks.board = 100.0; };
  specific = (removeAttrs blink [ "board" "kind" "schema" "acceptance" ]) // {
    acceptance = removeAttrs blink.acceptance [ "clocks" "max_hold_violations" "require_device_id" ];
  };
  modules = [ defaults clocks specific ];
  expected = builtins.listToAttrs (map (data: { name = data.id; value = data; }) raw);
  fixtures = [ sim raster ];
  registry = api.evalTargets (map (data: [ data ]) (builtins.attrValues migrated ++ fixtures));
  rejects = thunk: !(builtins.tryEval (builtins.deepSeq thunk true)).success;
  bad = module: rejects (api.evalTarget [ blink module ]);
  changed = attrs: api.evalTarget [ (blink // attrs) ];
in
assert registry == expected;
assert builtins.attrNames migrated == builtins.attrNames (removeAttrs expected [ sim.id raster.id ]);
assert api.resolveTarget migrated "fpgatool/kitchen-sink-demo" == expected."fpgatool/kitchen-sink-demo";
assert migrated."fpgatool/kitchen-sink-demo".design.entry == "tools/fpgatool/examples/kitchen_sink_demo.py";
assert api.evalTarget modules == blink;
assert api.evalTarget [ { imports = modules; } ] == blink;
assert api.evalTarget [ { imports = lib.reverseList modules; } ] == blink;
assert api.evalTarget [ { board = lib.mkDefault "other"; } blink ] == blink;
assert builtins.toJSON (api.evalTarget modules) == builtins.toJSON (api.evalTarget (lib.reverseList modules));
assert builtins.toJSON registry == builtins.toJSON (api.evalTargets (map (data: [ data ]) (lib.reverseList raw)));
assert api.resolveTarget registry "raster-engine" == raster;
assert api.resolveTarget registry "fpgatool/blink" == blink;
assert rejects (api.resolveTarget registry "missing");
assert (api.evalTarget [ (sim // { backend = "fpgatool-python"; }) ]).backend == "fpgatool-python";
assert bad { extra = true; };
assert rejects (changed { design = blink.design // { entry = "${./target-modules.nix}"; }; });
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
