{
  id = "examples/vga-1080p-bars";
  kind = "board";
  board = "basys3";
  backend = "fpgatool-openxc7";
  design = {
    entry = "platform/fpgatool/examples/vga_1920_1080_test_bars.py";
    inputs = import ./_inputs.nix;
  };
  implementation = {
    synthesis = "auto-pipelined";
    bitstream = "vga_1920_1080_test_bars";
  };
  acceptance = {
    checks = [ "standard-pins" ];
    clocks.pixel = 148.5;
  };
  qualification = {
    checks = [ "vga-test-bars-native" "vga-compiler-elaboration" "vga-pixel-clock-native" ];
    references = [ "docs/migrations/fpgatool-basys3-hardware-validation.md" ];
  };
  physical = {
    tests = [
      {
        id = "monitor-pattern";
        kind = "vga";
        instructions = "After authorized volatile configuration, inspect the actual monitor and its reported input resolution/refresh; observe several seconds of stable output, every color bar, four corners, edge-center ticks and center X. Report any cropping, distortion, flicker or loss of sync.";
        expected = "Stable 1920x1080 at approximately 60 Hz, seven near-equal vertical bars (white, yellow, cyan, green, magenta, red, blue), black geometry markers at all corners and edge centers, and a centered X without distortion.";
        destructive = false;
      }
    ];
  };
}
