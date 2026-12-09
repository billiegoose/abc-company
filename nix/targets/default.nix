# Explicit registry of migrated targets, independent of the legacy TOML files.
{ lib }:
let
  parity = import ./fpgatool/parity.nix;
  vga = import ./fpgatool/vga-bars.nix;
  uartFont = import ./fpgatool/uart-font.nix;
in lib.evalTargets ([
  [ ../../tools/fpgatool/targets/flash-spi-read/target.nix ]
  [ ../../tools/fpgatool/targets/flash-dspi-read/target.nix ]
  [ ../../tools/fpgatool/targets/flash-qspi-read/target.nix ]
  [ ../../tools/fpgatool/targets/flash-spi-write/target.nix ]
  [ ../../tools/fpgatool/targets/flash-qspi-write/target.nix ]
  [ ./fpgatool/blink.nix ]
  [ ./fpgatool/blink-vivado.nix ]
  [ ./fpgatool/led-chaser.nix ]
  [ ./fpgatool/uart-echo.nix ]
  [ ./fpgatool/mouse-demo.nix ]
  [ ./fpgatool/kitchen-sink-monolithic.nix ]
  [ ../../tools/fpgatool/targets/kitchen-sink-composed/target.nix ]
  [ ./fpgatool/fault-reporter-demo.nix ]
  [ ./fpgatool/uart-text-capture.nix ]
  [ ../../projects/raster-engine/fpga-targets/runtime/module.nix ]
] ++ builtins.concatMap (mode: map (backend: [ (parity { inherit mode backend; }) ]) [
  "fpgatool-openxc7" "fpgatool-vivado"
]) [ "auto" "registers" ]
  ++ map (mode: [ (vga { inherit mode; }) ]) [ "480p" "600p" "720p" "1080p" ]
  ++ map (variant: [ (uartFont { inherit variant; }) ]) [ "binary" "aa" "rfv2" "rfv2-packed" ])
