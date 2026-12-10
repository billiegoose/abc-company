{
  id = "fpgatool/uart-echo";
  kind = "board";
  board = "basys3";
  backend = "fpgatool-openxc7";
  acceptance.clocks.board = 100.0;
  qualification.references = [ "docs/migrations/fpgatool-basys3-hardware-validation.md" ];
  design = {
    entry = "tools/fpgatool/examples/uart_echo.py";
    inputs = [
      "tools/fpgatool/examples/uart_echo.py"
      "tools/fpgatool/examples/hardware/uart_mailbox.py"
      "tools/fpgatool/examples/hardware/uart_rx.py"
      "tools/fpgatool/examples/hardware/uart_tx.py"
      "tools/fpgatool/examples/fpgatool_board"
      "tools/fpgatool/examples/hardware/__init__.py"
    ];
  };
  implementation.synthesis = "auto-pipelined";
  implementation.timing_model = "pinned-default";
  implementation.route.seed = 1;
  implementation.bitstream = "uart_echo";
  qualification.checks = [ "uart-echo-native" ];
  physical.tests = [
    {
      id = "echo-bytes";
      kind = "automated";
      assertion = "uart-echo";
      instructions = "After authorized volatile configuration, send ANANA! over the board USB-UART bridge at 115200 baud, 8-N-1.";
      expected = "Receive exactly the six transmitted bytes in order, with no missing or extra bytes.";
      destructive = false;
    }
  ];
}
