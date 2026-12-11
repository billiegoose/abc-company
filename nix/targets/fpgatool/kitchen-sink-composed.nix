{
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
    tests = [
      {
        id = "echo-bytes";
        kind = "automated";
        assertion = "uart-echo";
        instructions = "Send ANANA! over the selected board USB-UART bridge at 115200 baud, 8-N-1.";
        expected = "Exactly the six transmitted bytes in order without extras.";
        destructive = false;
      }
      {
        id = "controls";
        kind = "manual";
        instructions = "With all switches off, observe the moving LED and segment pattern. Toggle switches SW0 through SW15 individually. Hold BTNL and BTNR to reverse direction, BTNU and BTND to change speed, and BTNC to pause; release BTNC to resume.";
        expected = "One moving LED and segment with switches off; each switch inverts its corresponding LED and two segment positions. Left/right select opposite directions, up/down select approximately double/half speed, center pauses and release resumes.";
        destructive = false;
      }
      {
        id = "video-and-mouse";
        kind = "vga";
        instructions = "Observe the 1080p test pattern while moving the mouse across both axes to the edges. Press and release left, middle and right buttons; exercise the board controls while the image is displayed.";
        expected = "Stable 1920x1080 test bars and geometry markers, coherent cursor movement and click-color changes; board controls do not disrupt video.";
        destructive = false;
      }
    ];
  };
}
