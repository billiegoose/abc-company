{ lib }:
{
  # Research fixture only: evaluation does not implement or qualify a bitstream.
  additiveFixture = (import ./additive-fixture.nix { inherit lib; }).plans;
}
