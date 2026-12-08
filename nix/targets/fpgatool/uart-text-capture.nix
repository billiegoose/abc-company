# HDL simulation harness, not a board image or physical qualification.
{
  id = "fpgatool/uart-text-capture";
  kind = "simulation";
  class = "candidate";
  board = "basys3";
  backend = "fpgatool-hdl";
  design = {
    entry = "tools/fpgatool/examples/vga_uart_1920_1080_capture.py";
    inputs = [
      "tools/fpgatool/examples/vga_uart_1920_1080_capture.py"
      "tools/fpgatool/examples/hardware"
      "tools/fpgatool/examples/fpgatool_board"
    ];
  };
  qualification = {
    checks = [ "uart-text-hdl-capture" ];
    fixtures = [ "tools/fpgatool/assets/anana-readme-example.txt" ];
  };
}
