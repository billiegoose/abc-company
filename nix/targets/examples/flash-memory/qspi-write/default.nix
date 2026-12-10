{
  kind = "board";
  board = "basys3";
  backend = "fpgatool-openxc7";
  id = "examples/flash-qspi-write";
  design = {
    entry = "tools/fpgatool/examples/flash_qspi_write.py";
    inputs = import ./_inputs.nix;
  };
  implementation = {
    timing_model = "pinned-default";
    synthesis = "explicit-registers";
    route.seed = 2;
    bitstream = "flash_qspi_write";
  };
  acceptance = {
    clocks.board = 100.0;
    checks = [ "flash-pins" ];
  };
  qualification = {
    references = [ "tools/fpgatool/docs/flash-qualification.md" ];
    checks = [ "flash-qspi-write-native" "flash-compiler-elaboration" ];
  };
  physical = {
    tests = [
      {
        id = "scratch-persistence";
        kind = "manual";
        instructions = "Only in a separately authorized supervised session, audit the complete live flash and MFS1 journal, save the scratch sector, exercise the actual write firmware, independently read back the record, reload the same volatile image, and restore and verify every original flash byte.";
        expected = "Exact four-byte checked record, successful readback, reload persistence, transport-specific activity and complete original array restoration.";
        destructive = true;
        operations = [
          {
            kind = "flash-erase";
            start = 4128768;
            length = 65536;
            effect = "Only the explicitly authorized and independently audited final sector; not a permanent filesystem reservation.";
          }
          {
            kind = "flash-write";
            start = 4128768;
            length = 65536;
            effect = "Exact checked record and original scratch bytes for restoration; requires separate prior authorization.";
          }
        ];
      }
    ];
  };
}
