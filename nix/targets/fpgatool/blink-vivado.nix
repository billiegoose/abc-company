{
  imports = [ ./candidate.nix ];
  id = "fpgatool/blink-vivado";
  backend = "fpgatool-vivado";
  design = {
    entry = "tools/fpgatool/examples/blink.py";
    inputs = [
      "tools/fpgatool/examples/blink.py"
      "tools/fpgatool/examples/hardware/blink.py"
      "tools/fpgatool/examples/fpgatool_board"
    ];
  };
  implementation.synthesis = "explicit-registers";
  implementation.bitstream = "blink";
  qualification.checks = [ ];
  physical.tests = [
    {
      id = "blink-visible";
      kind = "manual";
      instructions = "Observe LD0 over several complete cycles after authorized volatile FPGA configuration.";
      expected = "LD0 alternates on and off at approximately 1 Hz; other LEDs and the seven-segment display remain dark.";
      destructive = false;
    }
  ];
}
