{ lib }:
{
  # Research fixture only: evaluation does not implement or qualify a bitstream.
  uartEcho = (import ./uart-echo.nix { inherit lib; }).plan;
  additiveFixture = (import ./additive-fixture.nix { inherit lib; }).plans;
}
