# The flake is only a pinned entry point to this ordinary Nix interface.
{ toolchain, nixpkgs, pipelinec }:
let
  lib = import ./lib { inherit (nixpkgs) lib; };
  fpgaTargets = import ./targets { inherit lib; };
  packagesFor = system: import ./packages {
    inherit toolchain system pipelinec fpgaTargets;
    pkgs = import nixpkgs { inherit system; };
  };
  forSystems = nixpkgs.lib.genAttrs (builtins.attrNames toolchain.packages);
in {
  inherit lib fpgaTargets;
  fpgaBoards = import ./boards.nix { inherit (nixpkgs) lib; };
  fpgaPlatforms.basys3.clockGeneration = import ../hardware/boards/basys3/clock-generation.nix;
  fpgaModules = import ./schemas;
  fpgaMachines = import ./machines { inherit (nixpkgs) lib; };
  fpgaStrictAdditiveDecoder = forSystems (system: let
    shell = toolchain.devShells.${system}.default;
    pkgs = import nixpkgs { inherit system; };
  in {
    bitread = "${shell.prjxray}/bin/bitread";
    python = "${pkgs.python312}/bin/python3";
    pythonPath = shell.openxc7PythonPath;
    database = "${toolchain.packages.${system}.nextpnr-patched}/share/nextpnr/external/prjxray-db/artix7";
  });
  fpgaMachineStrategies.additiveFixture = builtins.listToAttrs (map (backend: {
    name = backend; value = lib.evalStrictAdditive { inherit backend; plans = (import ./machines { inherit (nixpkgs) lib; }).additiveFixture; };
  }) [ "vivado" "openxc7" ]);
  fpgaMachineArtifacts.uartEcho = lib.generateMachine { plan = (import ./machines/uart-echo.nix { inherit (nixpkgs) lib; }).plan; top = "machine_top"; componentElaboration = true; };
  fpgaMachineArtifacts.userIo = lib.generateMachine { plan = (import ./machines/user-io.nix { inherit (nixpkgs) lib; }).plan; top = "user_io"; };
  fpgaMachineArtifacts.additiveFixture = builtins.mapAttrs (prefix: plan:
    lib.generateMachine { inherit plan; top = nixpkgs.lib.toLower prefix; }
  ) (import ./machines { inherit (nixpkgs) lib; }).additiveFixture;
  fpgaDevelopment = forSystems (system: import ./packages/development.nix {
    inherit lib toolchain system;
    packages = packagesFor system;
    pkgs = import nixpkgs { inherit system; };
  });
  fpgaSimulation = forSystems (system: import ./packages/simulation.nix {
    inherit toolchain system;
    packages = packagesFor system;
    pkgs = import nixpkgs { inherit system; };
  });
  packages = forSystems packagesFor;
  devShells = toolchain.devShells;
  checks = forSystems (system: import ./checks {
    inherit lib fpgaTargets;
    packages = packagesFor system;
    pkgs = import nixpkgs { inherit system; };
  });
}
