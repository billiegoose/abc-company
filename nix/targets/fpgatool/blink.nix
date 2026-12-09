{
  imports = [ ./openxc7-candidate.nix ];
  id = "fpgatool/blink";
  design = import ./blink-design.nix // {
    inputs = (import ./blink-design.nix).inputs ++ [ "tools/fpgatool/examples/hardware/__init__.py" ];
  };
  implementation.bitstream = "blink";
  qualification.checks = [ "blink-native" ];
  physical.tests = [
    {
      id = "blink-led-alternation";
      kind = "automated";
      assertion = "blink-led-alternation";
      instructions = "Capture on-demand APPLEPIE Board frames of the authorized LD0 and steady indicator regions after configuration.";
      expected = "LD0 shows at least three on/off transitions relative to a steady illuminated indicator.";
      destructive = false;
    }
    {
      id = "blink-visible";
      kind = "manual";
      instructions = "Observe LD0 cadence over several complete cycles and inspect the other user LEDs and seven-segment display.";
      expected = "Approximately one full cycle per second and all other user LEDs and segments dark.";
      destructive = false;
    }
  ];
}
