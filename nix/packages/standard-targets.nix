{ pkgs, packages, toolchain, system, fpgaTargets }:
let
  inherit (pkgs) lib;
  sources = import ../lib/sources.nix { inherit lib; };
  # Ordinary, source-based board designs. Machine, raster preparation and
  # prepared implementations remain in their respective graphs.
  targets = lib.filterAttrs (id: recipe:
    recipe.kind == "board" && recipe.backend == "fpgatool-openxc7" &&
    recipe.design ? entry && !(recipe.design ? prepare) &&
    id != "examples/blink"
  ) fpgaTargets;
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
      "${prefix}--pack" = packed;
      "${prefix}" = packed;
    } // lib.optionalAttrs (recipe.implementation ? verify) {
      "${prefix}--verify-rtl" = import ./parity-proof.nix {
        inherit pkgs elaboration;
        mode = recipe.implementation.verify;
      };
    };
in lib.foldl' (a: b: a // b) {} (lib.mapAttrsToList stages targets)
