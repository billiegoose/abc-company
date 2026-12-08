{ lib }:
let
  inherit (import ../lib { inherit lib; }) evalMachine generateMachine;
  io = import ../machines/user-io.nix { inherit lib; };
  plan = io.plan;
  generated = generateMachine { inherit plan; top = "user_io"; };
  reject = module: !(builtins.tryEval (builtins.deepSeq (evalMachine (io.modules ++ [ module ])) true)).success;
  checks = {
    wrongRate = reject { domains.sys_clk.rateHz = lib.mkForce 50000000; };
    wrongOscillator = reject { clockPins.sys_clk.pad = lib.mkForce "SW0"; };
    inventedClock = reject { domains.pixel = { rateHz = 148500000; edge = "rising"; reset = null; }; clockPins.pixel = { pad = "RsRx"; port = "pixel_clk"; }; };
    conflict = reject { pinBindings.btn_left.pads = lib.mkForce [ "BTNR" ]; };
    wrongDirection = reject { pinBindings.btn_left.pads = lib.mkForce [ "LD0" ]; };
    unknownPin = reject { pinBindings.btn_left.pads = lib.mkForce [ "UNKNOWN" ]; };
    wrongWidth = reject { pinBindings.sw.pads = lib.mkForce [ "SW0" ]; };
    wrongInterface = reject { components.demoChaser.ports.mask.protocol = lib.mkForce "wrong-protocol"; };
    wrongBackend = reject { backend = lib.mkForce "vivado"; };
  };
in assert builtins.all (x: x) (builtins.attrValues checks);
   assert generated.manifest.clocks.sys_clk.rateHz == 100000000;
   assert builtins.length generated.manifest.pins == 50;
   { inherit checks generated; }
