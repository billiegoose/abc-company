{ pkgs, packages, recipe }:
let
  root = ../..;
  paths = [
    "nix/checks/verify-blink-implementation.py"
    "nix/checks/test_implementation_bundle.py"
    "nix/packages/implementation-bundle.py"
    "platform/fpgatool/implementation.py"
    "platform/fpgatool/stage_contracts.py"
    "toolchains/fpgatool/toolchain/openxc7/acceptance.py"
    "toolchains/fpgatool/toolchain/openxc7/transforms.py"
    "toolchains/fpgatool/toolchain/openxc7/raster_memory_contract.py"
    "toolchains/fpgatool/toolchain/openxc7/entrant_memory_contract.py"
    "toolchains/fpgatool/toolchain/openxc7/raster_lane_contract.py"
    "toolchains/fpgatool/scripts/pad_bram_data_lanes.py"
    "toolchains/fpgatool/scripts/buffer_bram_inputs.py"
    "hardware/boards/basys3/pins.xdc"
    "platform/fpgatool/tests/test_openxc7_acceptance.py"
    "nix/checks/test_implementation_replay.py"
    "nix/checks/test_pack_bundle.py"
    "nix/packages/pack-bundle.py"
  ];
  source = pkgs.lib.fileset.toSource {
    inherit root;
    fileset = pkgs.lib.fileset.unions (map (name: root + "/${name}") paths);
  };
  # These deliberately failing pack graphs are opt-in diagnostic targets,
  # never ordinary flake checks. Their real acceptance dependency must fail.
  rejected = mode:
    let
      routed = pkgs.runCommand "blink-route-rejected-${mode}" { nativeBuildInputs = [ pkgs.python312 ]; } ''
        python3 -B ${./mutate-blink-route.py} ${../packages/implementation-bundle.py} ${packages.examples--blink--route} "$out" ${mode}
      '';
      accepted = packages.examples--blink--accept.override { inherit routed; };
    in packages.examples--blink--bitstream.override { inherit routed accepted; };
in pkgs.runCommand "blink-implementation-check" {
  nativeBuildInputs = [ pkgs.python312 ];
  passthru.rejectedHold = rejected "hold";
  passthru.rejectedClock = rejected "clock";
} ''
  export BLINK_RECIPE_JSON=${pkgs.writeText "blink-recipe-v1.json" (builtins.toJSON { inherit (recipe) id backend implementation acceptance; })}
  python3 -B ${source}/nix/checks/test_implementation_bundle.py
  python3 -B ${source}/nix/checks/test_implementation_replay.py
  python3 -B ${source}/nix/checks/test_pack_bundle.py
  mkdir "$out"
  cp ${packages.examples--blink--accept}/acceptance.json "$out/acceptance.json"
''
