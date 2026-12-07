{ lib }:
# Research fixture only: evaluation does not implement or qualify a bitstream.
{
  additiveFixture = builtins.mapAttrs (_: module: lib.evalMachine [ module ])
    (import ../../tools/fpgatool/experiments/additive/composition/fixture.nix);
}
