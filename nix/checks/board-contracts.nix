{ lib }:
let
  inherit (import ../lib/boards.nix { inherit lib; }) evalBoard hostBoard machineBoard;
  board = (import ../boards.nix { inherit lib; }).basys3;
  base = ../../hardware/boards/basys3/board.nix;
  rejects = changes: !(builtins.tryEval (builtins.deepSeq (evalBoard [ base changes ]) true)).success;
  checks = {
    device = board.fpga.part == "xc7a35tcpg236-1";
    clock = board.oscillators.sys_clk.rateHz == 100000000 && board.pins.oscillator.packagePin == "W5";
    flashLayout = board.flash == { size_bytes = 4194304; configuration_end_offset = 2228224; user_data_offset = 2228224; erase_block_bytes = 65536; filesystem_index_offset = 2359296; };
    projection = (hostBoard board).fpga.part == (machineBoard board).platform.part;
    unknownOption = rejects { typo = true; };
    invalidFamily = rejects { fpga.family = lib.mkForce "unknown"; };
    invalidTransport = rejects { live_programming.transport = lib.mkForce "unknown"; };
    invalidClockRate = rejects { oscillators.sys_clk.rateHz = lib.mkForce 0; };
    missingClockPad = rejects { oscillators.sys_clk.pad = lib.mkForce "missing"; };
    outputClockPad = rejects { oscillators.sys_clk.pad = lib.mkForce "LD0"; };
    duplicatePin = rejects { pins.LD0.packagePin = lib.mkForce "W5"; };
    invalidDirection = rejects { pins.LD0.direction = lib.mkForce "other"; };
    wrongChipdb = rejects { fpga.chipdb = lib.mkForce "xc7a50tcpg236.bin"; };
    invalidFlashType = rejects { flash.size_bytes = lib.mkForce "4194304"; };
    unsafeFlashStart = rejects { flash.user_data_offset = lib.mkForce 0; };
    unalignedFlashStart = rejects { flash.user_data_offset = lib.mkForce 2228225; };
    unsafeFilesystemIndex = rejects { flash.filesystem_index_offset = lib.mkForce 2162688; };
    outOfBoundsFilesystemIndex = rejects { flash.filesystem_index_offset = lib.mkForce 4194304; };
  };
in assert lib.all (x: x) (builtins.attrValues checks); checks
