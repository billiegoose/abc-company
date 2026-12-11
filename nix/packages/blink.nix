{ pkgs, packages, toolchain, system, recipe }:
let
  source = (import ../lib/sources.nix { inherit (pkgs) lib; }).boardDesign ../.. recipe;
  inherit (import ./openxc7-target.nix {
    inherit pkgs packages toolchain system recipe source;
    entry = recipe.design.entry;
    name = "blink";
  }) elaborate elaboration mapped routed accepted packed;
in assert recipe.implementation.timing_model == "pinned-default"; {
  examples--blink--elaborate = elaboration;
  examples--blink--map = mapped;
  examples--blink--route = routed;
  examples--blink--accept = accepted;
  examples--blink--bitstream = packed;
  examples--blink--pack = packed;
  examples--blink = packed;
  examples--blink--elaborate-explicit = elaborate "explicit-registers" true;
}
