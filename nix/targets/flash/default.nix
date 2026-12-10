# Flash-only view of the authoritative target registry.
{ lib }:
lib.filterAttrs (id: _: lib.hasPrefix "fpgatool/flash-" id)
  (import ../default.nix { lib = import ../../lib { inherit lib; }; })
