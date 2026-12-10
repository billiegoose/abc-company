{
  id = "fpgatool/blink-vivado";
  kind = "board";
  board = "basys3";
  design = import ./blink-design.nix;
  implementation = {
    synthesis = "explicit-registers";
    bitstream = "blink";
  };
  acceptance = {
    clocks.board = 100.0;
  };
  backend = "fpgatool-vivado";
  qualification = {
    references = [ "docs/migrations/fpgatool-basys3-hardware-validation.md" ];
    checks = [ ];
  };
  physical = {
    tests = [
      {
        id = "blink-visible";
        kind = "manual";
        instructions = "Observe LD0 over several complete cycles after authorized volatile FPGA configuration.";
        expected = "LD0 alternates on and off at approximately 1 Hz; other LEDs and the seven-segment display remain dark.";
        destructive = false;
      }
    ];
  };
}
