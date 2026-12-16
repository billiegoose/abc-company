{
  kind = "board";
  board = "basys3";
  backend = "fpgatool-openxc7";
  id = "examples/flash-qspi-write";
  design = {
    entry = "platform/fpgatool/examples/flash_qspi_write.py";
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
    references = [ "platform/fpgatool/docs/flash-qualification.md" ];
    checks = [ "flash-qspi-write-native" "flash-compiler-elaboration" ];
  };
  physical = {
    tests = [
      {
        id = "scratch-persistence";
        kind = "automated";
        assertion = "flash-scratch-persistence";
        instructions = "Under exclusive board lease and exact write authorization, acquire and audit two full flash backups, load the admitted volatile artifact, send Q14SAVE! once over UART at 115200 8-N-1 to save BCD 2468, independently dump the array, reload and query the stored record, then restore the original scratch sector and verify the full array and registers.";
        expected = "Exact record a52468b3, successful save UART diagnostic with flags 0x39 and reload diagnostic with flags 0x19, independent full-array comparison, and byte-identical original array restoration with register preservation.";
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
