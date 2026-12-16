{ pkgs, packages }:
let
  bars = packages.machine--kitchen-sink-bars--mapped;
  black = packages.machine--kitchen-sink-black--mapped;
  fixture = ../../platform/fpgatool/tests/uart_serial_fixture.py;
in pkgs.runCommand "fpga-kitchen-sink-composed-check" {
  nativeBuildInputs = [ pkgs.python312 pkgs.iverilog pkgs.yosys ];
} ''
  python3 -B ${./verify-kitchen-sink.py} ${bars} ${black} ${fixture} ${pkgs.yosys}/share/yosys/xilinx/cells_sim.v ${./video/platform.v} "$out"
''
