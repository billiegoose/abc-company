# Both backends share exact-RTL verification intent, not route/timing overrides.
{ mode, backend }:
let
  name = "pypeline-parity-${mode}";
  suffix = if backend == "fpgatool-vivado" then "-vivado" else "";
  entry = "tools/fpgatool/examples/pypeline_parity_${mode}.py";
in {
  id = "tests/regression-suite/${name}${suffix}";
  kind = "board";
  board = "basys3";

  inherit backend;
  design = {
    inherit entry;
    inputs = [
      entry
      "tools/fpgatool/examples/hardware/pypeline_parity.py"
      "tools/fpgatool/examples/fpgatool_board"
    ];
  };
  implementation = {
    synthesis = if mode == "auto" then "auto-pipelined" else "explicit-registers";
    bitstream = "${name}${suffix}";
    verify = "parity-${mode}";
  };
  acceptance = {
    clocks.board = 100.0;
  };
  qualification = {
    checks = [];
    fixtures = [ "tools/fpgatool/toolchain/tests/pypeline-parity/check.vhd" ];
  };
  physical = {
    tests = [ {
      id = "parity-output";
      kind = "manual";
      instructions = "After authorized volatile configuration, observe the Basys 3 indicators.";
      expected = "The seven-segment display stays dark. Verify cycle-level output with the recipe's GHDL fixture.";
      destructive = false;
    } ];
  };
}
