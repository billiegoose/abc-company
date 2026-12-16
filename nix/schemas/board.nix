# Physical development-board schema; independent of machine composition.
{ lib, ... }:
let
  inherit (lib) types mkOption;
  option = type: description: mkOption { inherit type description; };
  record = options: types.submodule { inherit options; };
  text = types.nonEmptyStr;
  positive = types.ints.positive;
  unsigned = types.ints.unsigned;
  pin = record {
    packagePin = option (types.strMatching "[A-Z]+[0-9]+") "Physical FPGA package pin identifier.";
    direction = option (types.enum [ "input" "output" "inout" ]) "Board peripheral signal direction relative to the FPGA.";
    ioStandard = option (types.enum [ "LVCMOS33" ]) "Supported electrical I/O standard for this pad.";
  };
  oscillator = record {
    pad = option text "Name of the input pad connected to the physical oscillator.";
    rateHz = option positive "Physical oscillator frequency in hertz.";
    edge = option (types.enum [ "rising" "falling" ]) "Active clock edge.";
    defaultPort = option (types.strMatching "[A-Za-z_][A-Za-z0-9_]*") "Default HDL clock port for a machine using this oscillator.";
  };
in {
  options = {
    name = option text "Human-readable development board model.";
    fpga = option (record {
      family = option (types.enum [ "artix7" ]) "Supported FPGA silicon family.";
      part = option (types.strMatching "xc7a[0-9]+t[a-z]+[0-9]+-[0-9]+") "Exact FPGA device, package and speed grade.";
      chipdb = option (types.strMatching "xc7a[0-9]+t[a-z]+[0-9]+[.]bin") "OpenXC7 device database filename.";
    }) "Physical FPGA device and implementation database.";
    backend = option (record {
      type = option (types.enum [ "pipelinec-openxc7" ]) "Supported legacy build adapter identifier (not a target backend selection).";
      constraints = option (types.strMatching "hardware/boards/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+[.]xdc") "XDC constraints path relative to repository.";
    }) "Board-specific build adapter configuration.";
    programmer = option (record {
      type = option (types.enum [ "openfpgaloader" ]) "Supported host programming tool.";
      board = option text "Programmer's board identifier.";
      load_mode = option (types.enum [ "sram" ]) "Volatile configuration mode.";
      program_mode = option (types.enum [ "flash" ]) "Persistent configuration mode.";
    }) "Physical configuration programming interface.";
    live_programming = option (record {
      transport = option (types.enum [ "digilent-xc7-user2-v1" ]) "Reviewed cable and FPGA live-programming protocol, independent of the asset format.";
    }) "Live application data programming interface.";
    flash = option (record {
      size_bytes = option positive "Total configuration SPI flash capacity in bytes.";
      configuration_end_offset = option positive "Exclusive end of the protected configuration erase region.";
      user_data_offset = option unsigned "First byte of the permitted user data region.";
      erase_block_bytes = option positive "Physical flash erase block size in bytes.";
      filesystem_index_offset = option unsigned "Start of the dedicated filesystem journal erase block.";
    }) "Configuration flash geometry and protected address ranges.";
    pins = option (types.attrsOf pin) "Named physical board pads and electrical properties.";
    oscillators = option (types.attrsOf oscillator) "Physical oscillators, keyed by their default clock domain names.";
  };
}
