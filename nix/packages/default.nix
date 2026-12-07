{ toolchain, system, pipelinec, pkgs }:
# Re-export the existing derivations unchanged; add only prepared compiler inputs.
toolchain.packages.${system} // (import ./pipelinec.nix {
  inherit pkgs pipelinec;
  openxc7Shell = toolchain.devShells.${system}.default;
  openxc7Packages = toolchain.packages.${system};
  simulationShell = toolchain.devShells.${system}.simulation;
})
