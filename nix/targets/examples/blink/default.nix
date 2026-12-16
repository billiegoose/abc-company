{
  id = "examples/blink";
  kind = "board";
  board = "basys3";
  backend = "fpgatool-openxc7";
  design = {
    entry = "platform/fpgatool/examples/blink.py";
    inputs = import ./_inputs.nix;
  };
  implementation = {
    synthesis = "auto-pipelined";
    timing_model = "pinned-default";
    route.seed = 1;
    bitstream = "blink";
  };
  acceptance = {
    clocks.board = 100.0;
  };
  qualification = {
    references = [ "docs/migrations/fpgatool-basys3-hardware-validation.md" ];
    checks = [ "blink-native" ];
  };
  physical = {
    tests = [
      {
        id = "blink-visible";
        kind = "manual";
        instructions = "Observe LD0 cadence over several complete cycles and inspect the other user LEDs and seven-segment display.";
        expected = "Approximately one full cycle per second and all other user LEDs and segments dark.";
        destructive = false;
      }
    ];
  };
}
