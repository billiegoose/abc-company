{ ... }:
{
  imports = [ ../../../../nix/targets/flash/common.nix ];
  id = "fpgatool/flash-dspi-read";
  design = {
    entry = "tools/fpgatool/examples/flash_dspi_read.py";
    inputs = [ "tools/fpgatool/examples/flash_dspi_read.py" "tools/fpgatool/examples/hardware" "tools/fpgatool/examples/fpgatool_board" ];
  };
  implementation = {
    bitstream = "flash_dspi_read";
  };
  qualification = {
    checks = [ "flash-dspi-read-native" "flash-compiler-elaboration" ];
    fixtures = [ "tools/fpgatool/assets/tiny_e_book.txt" ];
  };
  physical = {
    tests = [
      {
        id = "known-text";
        kind = "automated";
        assertion = "flash-known-text";
        instructions = "Under authorized volatile load, compare transport-specific UART diagnostic bytes against the independently verified existing text fixture; no array writes or erases.";
        expected = "Exact known text window and lookahead, valid idle status, and the required transport activity flags; no fallback transport.";
        destructive = false;
      }
    ];
  };
}
