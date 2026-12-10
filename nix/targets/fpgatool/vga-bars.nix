# The 480p target is fabric-clocked; the other modes use dedicated pixel clocks.
{ mode }:
let
  modes = {
    "480p" = { stem = "vga_test_bars"; resolution = "640x480"; refresh = "59.52"; clocks.board = 100.0; };
    "600p" = { stem = "vga_800_600_test_bars"; resolution = "800x600"; refresh = "60.32"; clocks.pixel = 40.0; };
    "720p" = { stem = "vga_1280_720_test_bars"; resolution = "1280x720"; refresh = "60"; clocks.pixel = 74.25; };
    "1080p" = { stem = "vga_1920_1080_test_bars"; resolution = "1920x1080"; refresh = "60"; clocks.pixel = 148.5; };
  };
  cfg = modes.${mode};
  examples = "tools/fpgatool/examples";
  entry = "${examples}/${cfg.stem}.py";
in {
  id = "fpgatool/vga-${mode}-bars";
  kind = "board";

  board = "basys3";
  backend = "fpgatool-openxc7";
  design = {
    inherit entry;
    inputs = [ entry "${examples}/hardware/vga_test_bars.py" "${examples}/fpgatool_board" ]
      ++ (if mode == "480p" then [] else [ "${examples}/hardware/xilinx7_clock.py" ]);
  };
  implementation = {
    synthesis = "auto-pipelined";
    bitstream = cfg.stem;
  };
  acceptance = {
    clocks = cfg.clocks;
  };
  qualification = {
    checks = [ "vga-test-bars-native" "vga-compiler-elaboration" "vga-pixel-clock-native" ];
    references = [ "docs/migrations/fpgatool-basys3-hardware-validation.md" ];
  };
  physical = {
    tests = [ {
      id = "monitor-pattern";
      kind = "vga";
      instructions = "After authorized volatile configuration, inspect the actual monitor and its reported input resolution/refresh; observe several seconds of stable output, every color bar, four corners, edge-center ticks and center X. Report any cropping, distortion, flicker or loss of sync.";
      expected = "Stable ${cfg.resolution} at approximately ${cfg.refresh} Hz, seven near-equal vertical bars (white, yellow, cyan, green, magenta, red, blue), black geometry markers at all corners and edge centers, and a centered X without distortion.";
      destructive = false;
    } ];
  };
}
