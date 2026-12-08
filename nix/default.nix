# The flake is only a pinned entry point to this ordinary Nix interface.
{ toolchain, nixpkgs, pipelinec }:
let
  lib = import ./lib { inherit (nixpkgs) lib; };
  packagesFor = system: import ./packages {
    inherit toolchain system pipelinec;
    pkgs = import nixpkgs { inherit system; };
  };
  forSystems = nixpkgs.lib.genAttrs (builtins.attrNames toolchain.packages);
in {
  inherit lib;
  fpgaModules = import ./modules;
  fpgaTargets = import ./targets/flash { inherit (nixpkgs) lib; };
  fpgaMachines = import ./machines { inherit lib; };
  packages = forSystems packagesFor;
  devShells = toolchain.devShells;
  checks = forSystems (system: import ./checks {
    inherit lib;
    packages = packagesFor system;
    pkgs = import nixpkgs { inherit system; };
  });
}
