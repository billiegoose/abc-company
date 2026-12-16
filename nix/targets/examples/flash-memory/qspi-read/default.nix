{
  kind = "board";
  board = "basys3";
  backend = "fpgatool-openxc7";
  id = "examples/flash-qspi-read";
  design = {
    entry = "platform/fpgatool/examples/flash_qspi_read.py";
    inputs = import ./_inputs.nix;
  };
  implementation = {
    timing_model = "pinned-default";
    synthesis = "explicit-registers";
    bitstream = "flash_qspi_read";
    route = {
      seed = 2;
    };
  };
  acceptance = {
    clocks.board = 100.0;
    checks = [ "flash-pins" ];
  };
  qualification = {
    references = [ "platform/fpgatool/docs/flash-qualification.md" ];
    checks = [ "flash-qspi-read-native" "flash-compiler-elaboration" ];
    fixtures = [ "platform/fpgatool/assets/tiny_e_book.txt" ];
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
