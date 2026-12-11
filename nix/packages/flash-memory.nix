{ pkgs, packages, toolchain, system, fpgaTargets }:
let
  inherit (pkgs) lib;
  sources = import ../lib/sources.nix { inherit lib; };
  targets = lib.filterAttrs (id: _: lib.hasPrefix "examples/flash-" id) fpgaTargets;
  stages = id: recipe:
    let
      prefix = lib.replaceStrings [ "/" ] [ "--" ] id;
      name = recipe.implementation.bitstream;
      inherit (import ./openxc7-target.nix {
        inherit pkgs packages toolchain system recipe name;
        source = sources.boardDesign ../.. recipe;
        entry = recipe.design.entry;
      }) elaboration mapped routed accepted packed;
    in {
      "${prefix}--elaborate" = elaboration;
      "${prefix}--map" = mapped;
      "${prefix}--route" = routed;
      "${prefix}--accept" = accepted;
      "${prefix}--bitstream" = packed;
      "${prefix}" = packed;
    };
in lib.foldl' (a: b: a // b) {} (lib.mapAttrsToList stages targets)
