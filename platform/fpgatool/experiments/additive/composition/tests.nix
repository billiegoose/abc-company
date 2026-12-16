{ nixpkgs ? import ./nixpkgs.nix }:
let
  lib = import (nixpkgs + "/lib");
  fixture = (import ./fixture.nix).ABC.imports;
  resolve = modules: import ./resolve.nix { inherit lib modules; };
  plans = import ./plan.nix { inherit nixpkgs; };
  base = plans.ABC;
  rejects = modules: !(builtins.tryEval (builtins.deepSeq (resolve modules) true)).success;
  withFault = fault: fixture ++ [ fault ];
  addConnection = launch: capture: withFault {
    components.a = lib.mkForce (base.components.a // {
      registers = lib.unique (base.components.a.registers ++ [ launch ]);
      ports = base.components.a.ports // {
        extra = base.components.a.ports.data_out // { register = launch; };
      };
    });
    components.c = lib.mkForce (base.components.c // {
      registers = lib.unique (base.components.c.registers ++ [ capture ]);
      ports = base.components.c.ports // {
        extra = base.components.c.ports.data_in // { register = capture; };
      };
    });
    links.AC = { from = { layer = "a"; port = "extra"; }; to = { layer = "c"; port = "extra"; }; };
  };
  replaceB = change: withFault { components.b = lib.mkForce (base.components.b // change); };
  b = base.components.b;
in
assert base.ownership == builtins.fromJSON (builtins.readFile ../ownership.example.json);
assert (resolve (lib.reverseList fixture)) == base;
assert plans.A.order == [ "a" ] && plans.A.ownership.interfaces == {};
assert plans.AB.order == [ "a" "b" ] && builtins.attrNames plans.AB.ownership.interfaces == [ "AB" ];
assert base.qualification == [
  "fixture.ab-handoff" "fixture.bc-handoff" "fixture.counter" "fixture.route" "fixture.rtl" "fixture.timing"
];
assert rejects (withFault { components.b = b; });
assert rejects (withFault { pinBindings.c.c_out = lib.mkForce { pad = "led1"; port = "data_out"; }; });
assert rejects (withFault { pinBindings.a.clk = lib.mkForce { pad = "led2"; port = "clk"; }; });
assert rejects (withFault { links.BC.from.layer = lib.mkForce "missing"; });
assert rejects (withFault { order = lib.mkForce [ "a" "c" "b" ]; });
assert rejects (withFault { links.extra = base.links.AB; });
assert rejects (withFault { links = lib.mkForce { inherit (base.links) BC; }; });
assert rejects (replaceB { instance = "u_a"; });
assert rejects (replaceB { identity = base.components.a.identity; });
assert rejects (replaceB { clocks.sys_clk = { port = "clk"; rateHz = 50000000; }; });
assert rejects (replaceB { ports = b.ports // { data_in = b.ports.data_in // { width = 2; }; }; });
assert (resolve (addConnection "extra_launch" "extra_capture")).ownership.interfaces.AC.sink_register == "u_c.extra_capture";
assert rejects (addConnection "extra_launch" "sampled");
assert rejects (addConnection "data_out" "extra_capture");
"additive composition tests passed"
