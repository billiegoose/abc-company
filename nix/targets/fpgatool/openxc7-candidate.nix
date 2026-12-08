{ lib, ... }:
{
  imports = [ ./candidate.nix ];
  backend = "fpgatool-openxc7";
  implementation = {
    synthesis = lib.mkDefault "auto-pipelined";
    timing_model = "pinned-default";
    route.seed = 1;
  };
}
