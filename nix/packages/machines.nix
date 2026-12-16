{ pkgs, packages, toolchain, system }:
let
  inherit (pkgs) lib;
  fixture = import ../machines/additive-fixture.nix { inherit lib; };
  inherit (import ../lib { inherit lib; }) evalMachine;
  b = fixture.plans.ABC.components.b;
  replacement = evalMachine (fixture.modules.ABC ++ [{
    components.b = lib.mkForce (b // {
      identity = b.identity // { version = "2"; };
      views.rtl = b.views.rtl // { sources = [ "hardware/components/additive-fixture/layer_b_replacement.v" ]; };
    });
  }]);
  plans = fixture.plans // { ABCReplacement = replacement; };
  build = mode: prefix: plan: import ./machine.nix {
    inherit pkgs packages toolchain system plan mode;
    name = lib.toLower prefix;
  };
  expose = mode: builtins.listToAttrs (lib.concatLists (lib.mapAttrsToList (prefix: plan:
    let d = build mode prefix plan; name = "machine--${lib.toLower prefix}--${mode}";
    in [{ inherit name; value = d; }] ++ map (stage: { name = "${name}--${stage}"; value = d.${stage}; }) [ "mapped" "routed" "accepted" ]) plans));
in expose "linked" // expose "monolithic-control" // {
  machine--uart-echo--linked--mapped = (build "linked" "uart-echo" (import ../machines/uart-echo.nix { inherit lib; }).plan).mapped;
}
