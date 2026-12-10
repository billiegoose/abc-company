let original = import ./kitchen-sink-demo.nix;
in {
  id = "fpgatool/kitchen-sink-composed";
  kind = "board";
  board = "basys3";
  backend = "fpgatool-openxc7";
  acceptance = {
    clocks.board = 100.0;
    clocks.pixel = 148.5;
  };
  aliases = [ "fpgatool/kitchen-sink-demo" "kitchen-sink-demo" "kitchen-sink-composed" "kitchen-sink" ];

  design = {
    machine = "kitchen-sink-bars";
    inputs = [ "flake.nix" "flake.lock" "nix" "tools/fpgatool/examples/hardware" "tools/fpgatool/examples/fpgatool_board" "tools/fpgatool/toolchain" "tools/fpgatool/boards" ];
  };
  implementation = {
    timing_model = "pinned-default";
    synthesis = "explicit-registers";
    bitstream = "kitchen_sink_composed_bars";
    route.seed = 1;
  };
  qualification = {
    references = [ "docs/migrations/fpgatool-basys3-hardware-validation.md" ];
    checks = [ "kitchen-sink-composed" ];
  };
  physical = {
    tests = original.physical.tests;
  };
}
