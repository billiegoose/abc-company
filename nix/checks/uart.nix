{ pkgs, packages }:
let
  uart = packages.component--uart;
  echo = packages.component--uart-echo-policy;
  linked = packages.machine--uart-echo--linked--mapped;
  nativeSource = (import ../lib/sources.nix { inherit (pkgs) lib; }).select {
    root = ../..;
    name = "uart-component-native-source";
    files = uart.contract.sources ++ echo.contract.sources ++ [
      "platform/fpgatool/tests/uart_serial_fixture.py"
      "platform/fpgatool/tests/test_uart_components.py"
      "platform/fpgatool/tests/test_uart_mailbox_equivalence.py"
      "hardware/python/hardware/uart_mailbox.py"
      "platform/fpgatool/tests/test_uart_serial_fixture.py"
      "platform/fpgatool/tests/test_peripheral_demos.py"
      "platform/fpgatool/tests/reference/uart.py"
      "platform/fpgatool/qualification_physical.py"
    ];
  };
  rejects = d: !(builtins.tryEval (builtins.deepSeq d.drvPath true)).success;
  definitions = (import ../machines/uart-echo.nix { inherit (pkgs) lib; }).plan.components;
  wrongClock = uart.override { component = definitions.uart // { clocks.sys_clk = definitions.uart.clocks.sys_clk // { rateHz = 50000000; }; }; };
  wrongProtocol = uart.override { component = definitions.uart // { ports = definitions.uart.ports // { rx = definitions.uart.ports.rx // { protocol = "registered-vector-v1"; }; }; }; };
  bridge = pkgs.lib.fileset.toSource { root = ../packages; fileset = pkgs.lib.fileset.unions [ ../packages/link-machine.py ../packages/component-netlist.py ../packages/implementation-bundle.py ]; };
in assert rejects wrongClock; assert rejects wrongProtocol;
 pkgs.runCommand "fpga-uart-components-check" { nativeBuildInputs = [ pkgs.python312 pkgs.yosys pkgs.iverilog packages.pipelinec-simulation-environment ]; } ''
  export PYPELINEC_CACHE_DIR="$TMPDIR/cache"
  export HOME="$TMPDIR"
  python3 -B -m unittest discover -s "${nativeSource}/platform/fpgatool/tests" -p test_uart_serial_fixture.py -v
  pipelinec-python -B -c 'import sys, unittest; sys.path.insert(0, "${nativeSource}/platform/fpgatool/tests"); suite=unittest.defaultTestLoader.loadTestsFromName("test_uart_components"); result=unittest.TextTestRunner(verbosity=2).run(suite); sys.exit(not result.wasSuccessful() or result.testsRun != 2)'
  pipelinec-python -B -c 'import sys, unittest; sys.path.insert(0, "${nativeSource}/platform/fpgatool/tests"); suite=unittest.defaultTestLoader.loadTestsFromName("test_uart_mailbox_equivalence"); result=unittest.TextTestRunner(verbosity=2).run(suite); sys.exit(not result.wasSuccessful() or result.skipped or result.testsRun != 3)'
  python3 -B ${./verify-uart.py} ${bridge}/link-machine.py ${pkgs.yosys}/share/yosys/xilinx/cells_sim.v ${../../platform/fpgatool/tests/uart_serial_fixture.py} ${linked} ${uart} ${echo} "$out"
''
