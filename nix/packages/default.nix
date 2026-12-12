{ toolchain, system, pipelinec, pkgs, fpgaTargets }:
# Re-export the existing derivations unchanged; add only prepared compiler inputs.
let
  packages = toolchain.packages.${system} // (import ./pipelinec.nix {
    inherit pkgs pipelinec;
    openxc7Shell = toolchain.devShells.${system}.default;
    openxc7Packages = toolchain.packages.${system};
    simulationShell = toolchain.devShells.${system}.simulation;
  });
  videoPackages = import ./video.nix { inherit pkgs packages; };
  components = packages // { component--user-io = import ./user-io.nix { inherit pkgs; button = components.component--button; }; } // (import ./blink.nix { inherit pkgs packages toolchain system; recipe = fpgaTargets."examples/blink"; }) // (import ./components.nix { inherit pkgs packages; }) // (import ./machines.nix { inherit pkgs packages toolchain system; })
 // videoPackages // (import ./video-machines.nix { inherit pkgs packages toolchain system videoPackages; });
in components // (import ./user-io-machine.nix { inherit pkgs packages toolchain system components; recipe = fpgaTargets."fpgatool/led-chaser"; })
 // (import ./kitchen-sink.nix { inherit pkgs packages toolchain system components; })
 // (import ./raster.nix { inherit pkgs packages toolchain system; recipe = fpgaTargets."raster-engine/runtime"; })
 // (import ./standard-targets.nix { inherit pkgs packages toolchain system fpgaTargets; })
 // (import ./uart-capture.nix { inherit pkgs packages toolchain system; recipe = fpgaTargets."tests/uart-text-capture"; })
