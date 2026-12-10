# Adapter from the authoritative board to the generic machine interface.
{ lib, ... }:
(import ../../lib/boards.nix { inherit lib; }).machineBoard
  (import ../../boards.nix { inherit lib; }).basys3
