{ lib }:
{
  kitchenSink = (import ./kitchen-sink.nix { inherit lib; }).plans;
  # Research fixture only: evaluation does not implement or qualify a bitstream.
  video1080p = (import ./video.nix { inherit lib; }).plans;
  uartEcho = (import ./uart-echo.nix { inherit lib; }).plan;
  userIo = (import ./user-io.nix { inherit lib; }).plan;
  additiveFixture = (import ./additive-fixture.nix { inherit lib; }).plans;
}
