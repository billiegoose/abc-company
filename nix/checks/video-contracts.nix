{ lib }:
let
  video = import ../machines/video.nix { inherit lib; };
  authored = video.authored "bars";
  admit = cfg: (builtins.tryEval (builtins.deepSeq (video.evalVideo [ cfg ]) true)).success;
  mutate = patch: lib.recursiveUpdate authored patch;
  reject = patch: !(admit (mutate patch));
  checks = {
    bars = admit authored;
    black = admit (video.authored "black");
    equivalent = video.evalVideo [ authored ] == video.plans.bars;
    unknownBoard = reject { board = "unknown"; };
    wrongClock = reject { pixel.rateHz = 100000000; };
    falseClockOwner = reject { pixel.owner = "generator"; };
    crossDomain = reject { instances.mouse.domain = "sys_clk"; };
    wrongWidth = reject { components.mouse.ports.x.width = 11; };
    pairedProtocol = reject { components.generator.ports.r.protocol = "unknown-v1"; components.mouse.ports.r.protocol = "unknown-v1"; };
    swappedSync = reject { links.hs.from.port = "vs"; };
    falseLatency = reject { components.mouse.latency.out_hs.cycles = 2; };
    asyncPixel = reject { components.mouse.ports.x.clock = null; };
    falseLock = reject { pixel.lockRelease.synchronousReleaseEdges = 1; };
    wrongPad = reject { external.ps2Clock.pad = "PS2Data"; };
    pushPull = reject { components.mouse.ports.clk_release.protocol = "push-pull-v1"; };
    reversedRGB = reject { vga.r.pads = [ "VGA_R3" "VGA_R2" "VGA_R1" "VGA_R0" ]; };
    wrongBackend = reject { backend = "vivado"; };
    sameMouse = video.plans.bars.components.mouse == video.plans.black.components.mouse;
  };
in assert builtins.all (x: x) (builtins.attrValues checks); checks
