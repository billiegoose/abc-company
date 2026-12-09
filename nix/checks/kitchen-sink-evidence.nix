{ pkgs, packages, smoke, userIo, uart, video }:
let
  bars = packages.machine--kitchen-sink-bars--mapped;
  black = packages.machine--kitchen-sink-black--mapped;
  linked = packages.machine--uart-echo--linked--mapped;
  identities = pkgs.writeText "kitchen-sink-behavior-inputs.json" (builtins.toJSON {
    maps = { inherit bars black; };
    checks = { inherit smoke userIo uart video; };
    components = { userIo = packages.component--user-io; uart = packages.component--uart; echo = packages.component--uart-echo-policy; generator = packages.component--video-bars; mouse = packages.component--mouse-video; };
    uartLinked = linked;
  });
in pkgs.runCommand "fpga-kitchen-sink-behavior-proof" { nativeBuildInputs = [ pkgs.python312 ]; } ''
  mkdir "$out"
  cp ${identities} "$out/inputs.json"
  cp ${bars}/link-receipt.json "$out/bars-link.json"
  cp ${black}/link-receipt.json "$out/black-link.json"
  cp ${linked}/link-receipt.json "$out/uart-link.json"
  cp -r ${smoke} "$out/smoke"
  cp -r ${userIo} "$out/userIo"
  cp -r ${uart} "$out/uart"
  cp -r ${video} "$out/video"
  python3 -B ${./verify-kitchen-sink-evidence.py} "$out"
''
