{ lib }:
let
  evalBoard = modules:
    let
      board = (lib.evalModules { modules = [ ../schemas/board.nix ] ++ modules; }).config;
      f = board.flash;
      aligned = n: lib.mod n f.erase_block_bytes == 0;
      pins = map (pin: pin.packagePin) (builtins.attrValues board.pins);
      require = condition: message: lib.assertMsg condition "FPGA board: ${message}";
    in builtins.deepSeq board (
      assert require (pins != [] && lib.unique pins == pins) "missing or duplicate package pins";
      assert require (board.oscillators != {}) "missing oscillator";
      assert require (builtins.all (o: builtins.hasAttr o.pad board.pins && board.pins.${o.pad}.direction == "input") (builtins.attrValues board.oscillators)) "oscillator must use a declared input pad";
      assert require (board.fpga.chipdb == "${builtins.head (lib.splitString "-" board.fpga.part)}.bin") "chip database does not match FPGA part";
      assert require (builtins.all aligned [ f.size_bytes f.configuration_end_offset f.user_data_offset f.filesystem_index_offset ] &&
        f.configuration_end_offset <= f.user_data_offset && f.user_data_offset <= f.filesystem_index_offset &&
        f.filesystem_index_offset + f.erase_block_bytes < f.size_bytes) "unsafe flash geometry or partition boundaries";
      board);
  # Preserve the host CLI's existing interface without a second authored file.
  hostBoard = board: removeAttrs board [ "pins" "oscillators" ];
  machineBoard = board: {
    platform = {
      inherit (board.fpga) part;
      inherit (board) pins;
      oscillators = builtins.mapAttrs (_: o: removeAttrs o [ "defaultPort" ]) board.oscillators;
    };
    domains = builtins.mapAttrs (_: o: { inherit (o) rateHz edge; reset = null; }) board.oscillators;
    clockPins = builtins.mapAttrs (_: o: { inherit (o) pad; port = o.defaultPort; }) board.oscillators;
  };
in { inherit evalBoard hostBoard machineBoard; }
