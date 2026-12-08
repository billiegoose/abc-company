{ lib }:
let api = import ../../lib { inherit lib; };
in api.evalTargets (map (name: [ (../../../tools/fpgatool/targets + "/${name}/target.nix") ]) [
  "flash-spi-read" "flash-dspi-read" "flash-qspi-read" "flash-spi-write" "flash-qspi-write"
])
