{ lib, ... }:
let t = import ./hardware-types.nix { inherit lib; };
in {
  options.components = t.defaulted (t.uniqueAttrs t.component) {};
}
