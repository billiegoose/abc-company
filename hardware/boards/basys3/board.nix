# Physical board facts and supported programming interfaces.
{ lib, ... }:
let
  pins = direction: prefix: pads: builtins.listToAttrs (lib.imap0 (i: packagePin: {
    name = "${prefix}${toString i}";
    value = { inherit packagePin direction; ioStandard = "LVCMOS33"; };
  }) pads);
  named = direction: pads: builtins.mapAttrs (_: packagePin: {
    inherit packagePin direction; ioStandard = "LVCMOS33";
  }) pads;
in {
  name = "Digilent Basys 3";
  fpga = {
    family = "artix7";
    part = "xc7a35tcpg236-1";
    chipdb = "xc7a35tcpg236.bin";
  };
  backend = {
    type = "pipelinec-openxc7";
    constraints = "hardware/boards/basys3/pins.xdc";
  };
  programmer = {
    type = "openfpgaloader";
    board = "basys3";
    load_mode = "sram";
    program_mode = "flash";
  };
  live_programming.transport = "digilent-xc7-user2-v1";
  flash = {
    size_bytes = 4194304; # 0x400000, 32 Mbit
    # Physical readback confirms the first free erase block is 0x220000.
    configuration_end_offset = 2228224; # 0x220000
    user_data_offset = 2228224;
    erase_block_bytes = 65536; # 0x10000
    # Preserve legacy font and scene sectors at 0x220000 and 0x230000.
    filesystem_index_offset = 2359296; # 0x240000
  };
  oscillators.sys_clk = {
    pad = "oscillator";
    rateHz = 100000000;
    edge = "rising";
    defaultPort = "clk";
  };
  pins = named "input" { oscillator = "W5"; BTNL = "W19"; BTNR = "T17"; BTNU = "T18"; BTND = "U17"; BTNC = "U18"; RsRx = "B18"; }
    // pins "input" "SW" [ "V17" "V16" "W16" "W17" "W15" "V15" "W14" "W13" "V2" "T3" "T2" "R3" "W2" "U1" "T1" "R2" ]
    // pins "output" "LD" [ "U16" "E19" "U19" "V19" "W18" "U15" "U14" "V14" "V13" "V3" "W3" "U3" "P3" "N3" "P1" "L1" ]
    // pins "output" "AN" [ "U2" "U4" "V4" "W4" ]
    // named "output" { CA = "W7"; CB = "W6"; CC = "U8"; CD = "V8"; CE = "U5"; CF = "V5"; CG = "U7"; DP = "V7"; RsTx = "A18"; VGA_HS = "P19"; VGA_VS = "R19"; }
    // pins "output" "VGA_R" [ "G19" "H19" "J19" "N19" ]
    // pins "output" "VGA_G" [ "J17" "H17" "G17" "D17" ]
    // pins "output" "VGA_B" [ "N18" "L18" "K18" "J18" ]
    // named "inout" { PS2Clk = "C17"; PS2Data = "B17"; };
}
