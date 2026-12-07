# Ordinary Nix functions, independent of the flake interface.
{ lib }:
{
  evalMachine = modules: import ../../tools/fpgatool/experiments/additive/composition/resolve.nix {
    inherit lib modules;
  };
}
