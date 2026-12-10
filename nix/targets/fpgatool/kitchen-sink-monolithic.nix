{ lib, ... }:
{
  imports = [ ./kitchen-sink-demo.nix ];
  id = lib.mkForce "fpgatool/kitchen-sink-monolithic";

}
