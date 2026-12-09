# Ordinary Nix functions, independent of the flake interface.
{ lib }:
(import ./targets.nix { inherit lib; }) // (import ./hardware.nix { inherit lib; }) // {
  evalVideo = (import ../machines/video.nix { inherit lib; }).evalVideo;
  generateMachine = import ./generate-machine.nix { inherit lib; };
  sources = import ./sources.nix { inherit lib; };
}
