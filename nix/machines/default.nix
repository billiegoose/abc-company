{ lib }:
{
  # Research fixture only: evaluation does not implement or qualify a bitstream.
  video1080p = (import ./video.nix { inherit lib; }).plans;
  userIo = (import ./user-io.nix { inherit lib; }).plan;
  additiveFixture = (import ./additive-fixture.nix { inherit lib; }).plans;
}
