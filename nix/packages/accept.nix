{ pkgs, mapped, routed, recipeFile }:
let
  root = ../..;
  paths = [
    "nix/checks/verify-blink-implementation.py"
    "nix/packages/implementation-bundle.py"
    "tools/fpgatool/implementation.py"
    "tools/fpgatool/stage_contracts.py"
    "tools/fpgatool/toolchain/openxc7/acceptance.py"
    "tools/fpgatool/toolchain/openxc7/transforms.py"
    "tools/fpgatool/toolchain/openxc7/raster_memory_contract.py"
    "tools/fpgatool/toolchain/openxc7/entrant_memory_contract.py"
    "tools/fpgatool/toolchain/openxc7/raster_lane_contract.py"
    "tools/fpgatool/scripts/pad_bram_data_lanes.py"
    "tools/fpgatool/scripts/buffer_bram_inputs.py"
    "tools/fpgatool/boards/basys3/pins.xdc"
  ];
  source = pkgs.lib.fileset.toSource {
    inherit root;
    fileset = pkgs.lib.fileset.unions (map (name: root + "/${name}") paths);
  };
  receipt = pkgs.writeText "acceptance-inputs.json" (builtins.toJSON {
    schema = 1; stage = "accept"; backend = "openxc7";
    system = pkgs.stdenv.hostPlatform.system; device = "xc7a35tcpg236-1";
    tools = { inherit source recipeFile; python = pkgs.python312; };
    options = { qualification = "implementation-only"; };
  });
in pkgs.runCommand "fpga-accept-openxc7" { nativeBuildInputs = [ pkgs.python312 ]; } ''
  python3 -B ${source}/nix/checks/verify-blink-implementation.py \
    ${mapped} ${routed} "$out" ${receipt} ${recipeFile}
''
