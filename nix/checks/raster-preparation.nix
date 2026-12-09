{ pkgs, packages }:
let
  source = (import ../lib/sources.nix { inherit (pkgs) lib; }).raster ../..;
  prepared = packages.raster-engine--runtime--prepare;
in pkgs.runCommand "fpga-raster-preparation-check" {
  nativeBuildInputs = [ pkgs.python312 ];
} ''
  python3 -B ${./verify-raster-preparation.py} ${source} ${prepared}
  touch "$out"
''
