{
  imports = [ ./openxc7-candidate.nix ];
  id = "fpgatool/led-chaser";
  design = {
    entry = "tools/fpgatool/examples/led_chaser.py";
    inputs = [
      "tools/fpgatool/examples/led_chaser.py"
      "tools/fpgatool/examples/hardware/__init__.py"
      "tools/fpgatool/examples/fpgatool_board"
      "tools/fpgatool/examples/hardware/led_chaser.py"
      "tools/fpgatool/examples/hardware/buttons.py"
    ];
  };
  implementation.bitstream = "led_chaser";
  qualification.checks = [ "led-chaser-native" ];
  physical.tests = [
    {
      id = "controls";
      kind = "manual";
      instructions = "With all switches off, observe the moving LED and segment pattern. Toggle switches SW0 through SW15 individually. Hold BTNL and BTNR to reverse direction, BTNU and BTND to change speed, and BTNC to pause; release BTNC to resume.";
      expected = "One moving LED and segment with switches off; each switch inverts its corresponding LED and two segment positions. Left/right select opposite directions, up/down select approximately double/half speed, center pauses and release resumes.";
      destructive = false;
    }
  ];
}
