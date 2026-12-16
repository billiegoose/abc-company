{ lib, pkgs, packages, fpgaTargets }:
let
  plans = (import ../machines { inherit (pkgs) lib; }).additiveFixture;
  expected = builtins.fromJSON (builtins.readFile ../../platform/fpgatool/experiments/additive/ownership.example.json);
  nested = (builtins.fromJSON (builtins.readFile ../../toolchains/fpgatool/toolchain/flake.lock)).nodes;
  root = (builtins.fromJSON (builtins.readFile ../../flake.lock)).nodes;
  compositionTests = import ../../platform/fpgatool/experiments/additive/composition/tests.nix { nixpkgs = pkgs.path; };
  hardwareTests = import ./hardware-contracts.nix { inherit (pkgs) lib; };
  generationTests = import ./machine-generation.nix { inherit (pkgs) lib; };
  targetProjection = import ./target-modules.nix { inherit (pkgs) lib; inherit fpgaTargets; };
  boardProjection = builtins.mapAttrs (_: lib.hostBoard) (import ../boards.nix { inherit (pkgs) lib; });
  source = import ../lib/sources.nix { inherit (pkgs) lib; };
  machineGenerationSource = source.select {
    root = ../..;
    name = "machine-generation-oracles";
    files = [ "platform/fpgatool/experiments/additive/effective_constraints.py"
              "platform/fpgatool/experiments/additive/layers.v"
              "platform/fpgatool/experiments/additive/layers_tb.v"
              "platform/fpgatool/experiments/additive/a.xdc"
              "platform/fpgatool/experiments/additive/b.xdc"
              "platform/fpgatool/experiments/additive/c.xdc" ]
      ++ pkgs.lib.unique (pkgs.lib.concatMap (artifact: map (ref: ref.path) artifact.manifest.sources) (builtins.attrValues generationTests.generated));
  };
  pins = [ "openxc7" "nixpkgs" "flake-utils" "systems" ];
in rec {
  uart-text-hdl-capture = packages.tests--uart-text-capture;
  kitchen-sink-composed = import ./kitchen-sink.nix { inherit pkgs packages; };
  kitchen-sink-evidence = import ./kitchen-sink-evidence.nix { inherit pkgs packages; smoke = kitchen-sink-composed; userIo = user-io; uart = uart-components; video = video-hdl; };
  raster-preparation = import ./raster-preparation.nix { inherit pkgs packages; };
  video-timing = import ./video-timing.nix { inherit pkgs packages; };
  video-hdl = import ./video-hdl.nix { inherit pkgs packages; };
  video-contracts = pkgs.writeText "fpga-video-contracts-check" (builtins.toJSON (import ./video-contracts.nix { inherit (pkgs) lib; }));
  peripheral-libraries = import ./peripheral-libraries.nix { inherit pkgs packages; };
  uart-components = import ./uart.nix { inherit pkgs packages; };
  user-io = import ./user-io.nix { inherit pkgs packages; };
  machine-linking = import ./machine-linking.nix { inherit pkgs packages; };
  component-synthesis = import ./components.nix { inherit pkgs packages; };
  machine-generation = pkgs.runCommand "fpga-machine-generation-check" { nativeBuildInputs = [ pkgs.python312 pkgs.iverilog ]; } ''
    python3 ${./verify-machine-generation.py} ${machineGenerationSource} ${pkgs.writeText "machine-generation-tests.json" (builtins.toJSON generationTests)}
    touch "$out"
  '';
  board-contracts = pkgs.writeText "fpga-board-contracts-check" (builtins.toJSON (import ./board-contracts.nix { inherit (pkgs) lib; }));
  hardware-contracts = pkgs.writeText "fpga-hardware-contracts-check" (builtins.toJSON hardwareTests);
  target-modules = pkgs.runCommand "fpga-target-modules-check" { nativeBuildInputs = [ pkgs.python312 ]; } ''
    python3 -B ${../..}/projects/anana-i/scripts/generate_error_codes.py --check
    python3 -B ${../..}/platform/fpgatool/tests/test_python_source_closure.py
    python3 ${./verify-target-modules.py} ${../..} ${pkgs.writeText "fpga-target-projection-v1.json" (builtins.toJSON targetProjection)} ${pkgs.writeText "fpga-board-projection.json" (builtins.toJSON boardProjection)}
    touch "$out"
  '';
  pack-reproducibility = import ./pack-reproducibility.nix { inherit pkgs packages; };
  blink-reproducibility = import ./blink-reproducibility.nix { inherit pkgs packages; };
  blink-implementation = import ./blink-implementation.nix { inherit pkgs packages; recipe = fpgaTargets."examples/blink"; };
  blink-elaboration = import ./blink-elaboration.nix { inherit lib pkgs packages; recipe = fpgaTargets."examples/blink"; };
  compiler-compatibility = import ./compiler.nix { inherit lib pkgs packages; };
  architecture = assert builtins.all (suffix:
      let legacy = packages."fpgatool--kitchen-sink-demo${suffix}";
          canonical = packages."fpgatool--kitchen-sink-composed${if suffix == "" then "--bitstream" else suffix}";
      in legacy.drvPath == canonical.drvPath && legacy.outPath == canonical.outPath
    ) [ "" "--map" "--route" "--accept" "--bitstream" ];
    assert import ./strict-additive.nix { inherit (pkgs) lib; };
    assert import ./raster-graph.nix { inherit pkgs packages; recipe = fpgaTargets."raster-engine/runtime"; };
    assert import ./implementation-graph.nix { inherit pkgs packages; recipe = fpgaTargets."examples/blink"; };
    assert import ./elaboration-modes.nix { inherit (pkgs) lib; };
    assert builtins.all (name: root.${name}.locked == nested.${name}.locked) pins;
    assert plans.ABC.ownership == expected;
    assert compositionTests == "additive composition tests passed";
    pkgs.runCommand "fpga-architecture-check" {} ''
      printf '%s\n' 'reviewed toolchain pins and composition assertions passed' > "$out"
    '';
}
