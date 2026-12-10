{ pkgs, packages, toolchain, system, recipe }:
let
  source = (import ../lib/sources.nix { inherit (pkgs) lib; }).boardDesign ../.. recipe;
  inherit (import ./openxc7-target.nix {
    inherit pkgs packages toolchain system recipe source;
    entry = recipe.design.entry;
    name = "blink";
  }) elaborate elaboration mapped routed accepted packed;
in assert recipe.implementation.timing_model == "pinned-default"; {
  fpgatool--blink--elaborate = elaboration;
  fpgatool--blink--map = mapped;
  fpgatool--blink--route = routed;
  fpgatool--blink--accept = accepted;
  fpgatool--blink--bitstream = packed;
  fpgatool--blink = packed;
  fpgatool--blink--elaborate-explicit = elaborate "explicit-registers" true;
}
