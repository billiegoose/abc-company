{ toolchain, system, pipelinec, pkgs, fpgaTargets }:
# Re-export the existing derivations unchanged; add only prepared compiler inputs.
let
  packages = toolchain.packages.${system} // (import ./pipelinec.nix {
    inherit pkgs pipelinec;
    openxc7Shell = toolchain.devShells.${system}.default;
    openxc7Packages = toolchain.packages.${system};
    simulationShell = toolchain.devShells.${system}.simulation;
  });
in packages // (import ./blink.nix { inherit pkgs packages toolchain system; recipe = fpgaTargets."fpgatool/blink"; }) // (import ./components.nix { inherit pkgs packages; }) // (import ./machines.nix { inherit pkgs packages toolchain system; })
