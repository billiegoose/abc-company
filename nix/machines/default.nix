{ lib }:
{
  # Research fixture only: evaluation does not implement or qualify a bitstream.
  userIo = (import ./user-io.nix { inherit lib; }).plan;
  additiveFixture = (import ./additive-fixture.nix { inherit lib; }).plans;
}
