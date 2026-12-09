{
  imports = [ ./openxc7-candidate.nix ];
  id = "fpgatool/uart-echo";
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
