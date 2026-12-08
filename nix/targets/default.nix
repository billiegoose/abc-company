# Explicit registry of migrated targets, independent of the legacy TOML files.
{ lib }:
let
  parity = import ./fpgatool/parity.nix;
in lib.evalTargets ([
  [ ./fpgatool/blink.nix ]
  [ ./fpgatool/blink-vivado.nix ]
  [ ./fpgatool/led-chaser.nix ]
  [ ./fpgatool/uart-echo.nix ]
  [ ./fpgatool/mouse-demo.nix ]
  [ ./fpgatool/kitchen-sink-demo.nix ]
  [ ./fpgatool/fault-reporter-demo.nix ]
] ++ builtins.concatMap (mode: map (backend: [ (parity { inherit mode backend; }) ]) [
  "fpgatool-openxc7" "fpgatool-vivado"
]) [ "auto" "registers" ])
