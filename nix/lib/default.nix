# Ordinary Nix functions, independent of the flake interface.
{ lib }:
(import ./targets.nix { inherit lib; }) // {
  sources = import ./sources.nix { inherit lib; };
  evalMachine = modules: import ../../tools/fpgatool/experiments/additive/composition/resolve.nix {
    inherit lib modules;
  };
}
