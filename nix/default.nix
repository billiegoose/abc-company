# The flake is only a pinned entry point to this ordinary Nix interface.
{ toolchain, nixpkgs }:
let
  lib = import ./lib { inherit (nixpkgs) lib; };
  forSystems = nixpkgs.lib.genAttrs (builtins.attrNames toolchain.packages);
in {
  inherit lib;
  fpgaModules = import ./modules;
  fpgaMachines = import ./machines { inherit lib; };
  packages = forSystems (system: import ./packages { inherit toolchain system; });
  devShells = toolchain.devShells;
  checks = forSystems (system: import ./checks {
    inherit lib;
    pkgs = import nixpkgs { inherit system; };
  });
}
