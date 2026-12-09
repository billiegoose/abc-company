{ pkgs, packages }:
let
  source = pkgs.lib.fileset.toSource {
    root = ../../tools/fpgatool/toolchain/openxc7;
    fileset = ../../tools/fpgatool/toolchain/openxc7;
  };
  routed = packages.machine--video-bars--routed;
  mapped = packages.machine--video-bars--mapped;
in pkgs.runCommand "fpga-video-timing-check" { nativeBuildInputs = [ pkgs.python312 ]; } ''
  python3 -B ${./verify-video-timing.py} ${source} ${mapped} ${routed} "$out"
''
