{
  id = "fpgatool/fault-reporter-demo";
  kind = "board";
  board = "basys3";
  backend = "fpgatool-openxc7";
  acceptance.clocks.board = 100.0;
  design = {
    entry = "tools/fpgatool/examples/fault_reporter_demo.py";
    inputs = [
      "tools/fpgatool/examples/fault_reporter_demo.py"
      "tools/fpgatool/examples/hardware/__init__.py"
      "tools/fpgatool/examples/fpgatool_board"
      "tools/fpgatool/examples/hardware/buttons.py"
      "tools/fpgatool/examples/hardware/fault_reporter.py"
      "tools/fpgatool/examples/hardware/seven_segment_glyphs.py"
      "tools/fpgatool/examples/hardware/seven_segment_scan.py"
      "tools/fpgatool/examples/hardware/ram_ownership.py"
    ];
  };
  implementation.synthesis = "explicit-registers";
  implementation.timing_model = "pinned-default";
  implementation.route.seed = 1;
  implementation.bitstream = "fault_reporter_demo";
  qualification.checks = [ "fault-reporter-native" ];
  qualification.references = [ "docs/engineering/yardmaster-task-1-baseline-2026-12-01.md" ];
  physical.tests = [
    {
      id = "first-fault";
      kind = "manual";
      instructions = "After fresh volatile configuration, verify a dark display. Set switches to 0xABCD and press/release BTNC; then set 0x1234 and press/release BTNC again.";
      expected = "Display initially dark, then ABCD in hexadecimal (including seven-segment lowercase b/d glyphs), unchanged after the second write; decimal points off.";
      destructive = false;
    }
  ];
}
