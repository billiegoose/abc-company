# Explicit experimental recipe; not a registered production target.
{
  board = "basys3";
  backend = "fpgatool-openxc7";
  design = {
    entry = "tools/fpgatool/examples/mini_filesystem_demo.py";
    inputs = [
      "tools/fpgatool/examples/fpgatool_board/__init__.py"
      "tools/fpgatool/examples/fpgatool_board/basys3/__init__.py"
      "tools/fpgatool/examples/fpgatool_board/basys3/jtag_flash.py"
      "tools/fpgatool/examples/fpgatool_board/basys3/leds.py"
      "tools/fpgatool/examples/fpgatool_board/basys3/live_flash.py"
      "tools/fpgatool/examples/fpgatool_board/basys3/part35t.py"
      "tools/fpgatool/examples/fpgatool_board/basys3/qspi.py"
      "tools/fpgatool/examples/fpgatool_board/basys3/uart.py"
      "tools/fpgatool/examples/hardware/QSPI.py"
      "tools/fpgatool/examples/hardware/__init__.py"
      "tools/fpgatool/examples/hardware/flash.py"
      "tools/fpgatool/examples/hardware/live_flash.py"
      "tools/fpgatool/examples/hardware/live_flash_protocol.py"
      "tools/fpgatool/examples/hardware/uart_mailbox.py"
      "tools/fpgatool/examples/hardware/uart_rx.py"
      "tools/fpgatool/examples/hardware/uart_tx.py"
      "tools/fpgatool/examples/mini_filesystem_demo.py"
    ];
  };
  implementation = {
    synthesis = "explicit-registers";
    fixed_elaboration = true;
    timing_model = "pinned-default";
    bitstream = "mini_filesystem_demo";
    route.seed = 1;
  };
  acceptance.clocks = { board = 100.0; jtag_drck = 12.0; jtag_update = 12.0; };
}
