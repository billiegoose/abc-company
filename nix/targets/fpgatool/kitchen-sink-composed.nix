{ lib, ... }:
let original = import ./kitchen-sink-demo.nix;
in {
  imports = [ ./openxc7-candidate.nix ];
  id = "fpgatool/kitchen-sink-composed";
  aliases = [ "fpgatool/kitchen-sink-demo" "kitchen-sink-demo" "kitchen-sink-composed" "kitchen-sink" ];
  class = lib.mkForce "maintained";
  design = {
    machine = "kitchen-sink-bars";
    inputs = [ "flake.nix" "flake.lock" "nix" "tools/fpgatool/examples/hardware" "tools/fpgatool/examples/fpgatool_board" "tools/fpgatool/toolchain" "tools/fpgatool/boards" ];
  };
  implementation = { synthesis = lib.mkForce "explicit-registers"; bitstream = "kitchen_sink_composed_bars"; route.seed = 1; };
  acceptance.clocks.pixel = 148.5;
  qualification.checks = [ "kitchen-sink-composed" ];
  physical.tests = original.physical.tests;
}
