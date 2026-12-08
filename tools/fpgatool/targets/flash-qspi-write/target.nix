{ ... }:
{
  imports = [ ../../../../nix/targets/flash/common.nix ];
  id = "fpgatool/flash-qspi-write";
  design = {
    entry = "tools/fpgatool/examples/flash_qspi_write.py";
    inputs = [ "tools/fpgatool/examples/flash_qspi_write.py" "tools/fpgatool/examples/flash_write_qualification_stimulus.py" "tools/fpgatool/examples/hardware" "tools/fpgatool/examples/fpgatool_board" ];
  };
  implementation = {
    bitstream = "flash_qspi_write";
  };
  qualification = {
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
  implementation.route.seed = 2;
}
