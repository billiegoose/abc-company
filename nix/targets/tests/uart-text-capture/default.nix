# HDL simulation harness, not a board image or physical qualification.
{
  id = "tests/uart-text-capture";
  kind = "simulation";

  board = "basys3";
  backend = "fpgatool-hdl";
  design = {
    entry = "platform/fpgatool/examples/vga_uart_1920_1080_capture.py";
    inputs = import ./_inputs.nix;
  };
  qualification = {
    checks = [ "uart-text-hdl-capture" ];
    fixtures = [ "platform/fpgatool/assets/anana-readme-example.txt" ];
  };
}
