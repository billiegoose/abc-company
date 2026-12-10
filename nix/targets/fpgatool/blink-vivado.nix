{
  id = "fpgatool/blink-vivado";
  kind = "board";
  board = "basys3";
  acceptance.clocks.board = 100.0;
  qualification.references = [ "docs/migrations/fpgatool-basys3-hardware-validation.md" ];
  backend = "fpgatool-vivado";
  design = import ./blink-design.nix;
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
