# An explicit, ephemeral typed module, not another target registry.
{ pkgs, packages, toolchain, system, lib }:
{ modules, stagedRoot ? null }:
let
  recipe = lib.evalDevelopment modules;
  sources = lib.sources;
  stages = import ./openxc7-target.nix {
    inherit pkgs packages toolchain system recipe;
    source = sources.boardDesign (if stagedRoot == null then ../.. else stagedRoot) recipe;
    entry = recipe.design.entry;
    name = recipe.implementation.bitstream;
  };
  retired = "platform/fpgatool/examples/kitchen_sink_demo.py";
in
assert recipe.kind == "board" && recipe.backend == "fpgatool-openxc7";
assert recipe.design ? entry && !(recipe.design ? prepare) && !(recipe.design ? machine);
assert !(builtins.elem retired recipe.design.inputs);
assert recipe.design.entry != retired;
assert builtins.elem recipe.design.entry recipe.design.inputs;
{
  inherit recipe;
  elaborate = stages.elaboration;
  map = stages.mapped;
  route = stages.routed;
  accept = stages.accepted;
  pack = stages.packed;
}
