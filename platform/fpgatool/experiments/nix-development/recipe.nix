# No target registration. Both experiments consume the common typed stages.
{ mode }:
{
  board = "basys3";
  backend = "fpgatool-openxc7";
  design = {
    entry = "platform/fpgatool/experiments/nix-development/${mode}.py";
    inputs = [
      "platform/fpgatool/experiments/nix-development/${mode}.py"
      "hardware/boards/basys3/python/fpgatool_board/__init__.py"
      "hardware/boards/basys3/python/fpgatool_board/basys3/__init__.py"
      "hardware/boards/basys3/python/fpgatool_board/basys3/part35t.py"
      "hardware/boards/basys3/python/fpgatool_board/basys3/leds.py"
    ];
  };
  implementation = {
    synthesis = if mode == "automatic" then "auto-pipelined" else "explicit-registers";
    fixed_elaboration = mode == "registers";
    bitstream = "development-${mode}";
    timing_model = "pinned-default";
    route.seed = 2;
  };
  acceptance.clocks.board = 100.0;
}
