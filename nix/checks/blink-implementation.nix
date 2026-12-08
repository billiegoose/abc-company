{ pkgs, packages }:
let
  root = ../..;
  paths = [
    "nix/checks/verify-blink-implementation.py"
    "nix/checks/test_implementation_bundle.py"
    "nix/packages/implementation-bundle.py"
    "tools/fpgatool/implementation.py"
    "tools/fpgatool/recipes.py"
    "tools/fpgatool/toolchain/openxc7/acceptance.py"
    "tools/fpgatool/toolchain/openxc7/transforms.py"
    "tools/fpgatool/toolchain/openxc7/raster_memory_contract.py"
    "tools/fpgatool/scripts/pad_bram_data_lanes.py"
    "tools/fpgatool/scripts/buffer_bram_inputs.py"
    "tools/fpgatool/boards/basys3/pins.xdc"
    "tools/fpgatool/tests/test_openxc7_acceptance.py"
    "nix/checks/test_implementation_replay.py"
    "tools/fpgatool/targets/blink/target.toml"
  ];
  source = pkgs.lib.fileset.toSource {
    inherit root;
    fileset = pkgs.lib.fileset.unions (map (name: root + "/${name}") paths);
  };
in pkgs.runCommand "blink-implementation-check" { nativeBuildInputs = [ pkgs.python312 ]; } ''
  python3 -B ${source}/nix/checks/test_implementation_bundle.py
  python3 -B ${source}/nix/checks/test_implementation_replay.py
  mkdir "$out"
  python3 -B ${source}/nix/checks/verify-blink-implementation.py \
    ${packages.fpgatool--blink--map} ${packages.fpgatool--blink--route} > "$out/acceptance.json"
''
