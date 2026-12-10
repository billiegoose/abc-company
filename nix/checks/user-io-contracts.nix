{ lib }:
let
  inherit (import ../lib { inherit lib; }) evalMachine generateMachine;
  io = import ../machines/user-io.nix { inherit lib; };
  plan = io.plan;
  generated = generateMachine { inherit plan; top = "user_io"; componentElaboration = true; };
  # Construct one complete authored module for each probe. Appending a nested
  # override to a types.uniq option would test duplicate definitions instead
  # of the semantic admission rule we intend to exercise.
  authored = builtins.head io.modules;
  explicitClock = authored // { inherit (plan) domains clockPins; };
  evaluate = config: evalMachine [ config ];
  admit = config: (builtins.tryEval (builtins.deepSeq (evaluate config) true)).success;
  reject = config: !(admit config);
  mutate = patch: lib.recursiveUpdate authored patch;
  replaceComponent = name: component: authored // {
    components = authored.components // { ${name} = component; };
  };
  button = authored.components.buttonInput;
  chaser = authored.components.demoChaser;
  maskProtocol = protocol: mutate {
    components.switchInput.ports.mask.protocol = protocol;
    components.demoChaser.ports.mask.protocol = protocol;
  };
  externalProtocol = protocol: mutate { components.switchInput.ports.raw.protocol = protocol; };
  rate = hz: lib.recursiveUpdate explicitClock { domains.sys_clk.rateHz = hz; };
  oscillator = pad: lib.recursiveUpdate explicitClock { clockPins.sys_clk.pad = pad; };
  pads = name: value: mutate { pinBindings.${name}.pads = value; };
  latency = kind: cycles: mutate { components.buttonInput.latency.level = { inherit kind cycles; }; };
  unrelated = lib.recursiveUpdate (maskProtocol "unrecognized-v1") {
    components.switchInput = {
      identity = { vendor = "other"; library = "extensions"; name = "switch-input"; version = "1"; };
      ports.raw.protocol = "custom-external-v1";
    };
    components.demoChaser.identity = { vendor = "other"; library = "extensions"; name = "demo-chaser"; version = "1"; };
  };
  checks = {
    # Positive controls use the same construction paths as the bad probes.
    authoredEquivalent = evaluate authored == plan;
    explicitClockEquivalent = evaluate explicitClock == plan;
    customClockPort = (evaluate (lib.recursiveUpdate explicitClock { clockPins.sys_clk.port = "custom_clk"; })).clockPins.sys_clk.port == "custom_clk";
    unknownBoard = reject (mutate { board = "unknown"; });
    missingBoard = reject (removeAttrs authored [ "board" ]);
    conflictingPlatform = reject (authored // { inherit (plan) platform; });
    forgedBoardPin = reject (authored // { platform = plan.platform // { pins = plan.platform.pins // { BTNL = plan.platform.pins.BTNL // { packagePin = "Z99"; }; }; }; });
    validRate = admit (rate 100000000);
    validOscillator = admit (oscillator "oscillator");
    validPin = admit (pads "btn_left" [ "BTNL" ]);
    validPinWidth = admit (pads "sw" authored.pinBindings.sw.pads);
    validProtocol = admit (maskProtocol "switch-mask-v1");
    validExternal = admit (externalProtocol "async-pin-v1");
    validLatency = admit (latency "conditional" 2000002);
    validComponentReplacement = admit (replaceComponent "buttonInput" button);
    validBackend = admit (mutate { backend = "openxc7"; });
    unrelatedIntegrationProtocols = admit unrelated;
    wrongRate = reject (rate 50000000);
    wrongOscillator = reject (oscillator "SW0");
    inventedClock = reject (lib.recursiveUpdate explicitClock { domains.pixel = { rateHz = 148500000; edge = "rising"; reset = null; }; clockPins.pixel = { pad = "RsRx"; port = "pixel_clk"; }; });
    conflict = reject (pads "btn_left" [ "BTNR" ]);
    wrongDirection = reject (pads "btn_left" [ "LD0" ]);
    unknownPin = reject (pads "btn_left" [ "UNKNOWN" ]);
    wrongWidth = reject (pads "sw" [ "SW0" ]);
    wrongInterface = reject (mutate { components.demoChaser.ports.mask.protocol = "wrong-protocol"; });
    pairedUnknownProtocol = reject (maskProtocol "unrecognized-v1");
    pairedWrongKnownProtocol = reject (maskProtocol "async-pin-v1");
    unknownExternalProtocol = reject (externalProtocol "unrecognized-v1");
    wrongExternalProtocol = reject (externalProtocol "switch-mask-v1");
    wrongOutputProtocol = reject (mutate { components.demoChaser.ports.leds.protocol = "unrecognized-v1"; });
    wrongLatencyKind = reject (latency "combinational" 0);
    wrongLatencyCycles = reject (latency "conditional" 2000000);
    missingLatency = reject (replaceComponent "buttonInput" (builtins.removeAttrs button [ "latency" ]));
    missingCombinationalLatency = reject (replaceComponent "demoChaser" (chaser // { latency = builtins.removeAttrs chaser.latency [ "pattern" ]; }));
    wrongVersion = reject (mutate { components.switchInput.identity.version = "2"; });
    wrongBackend = reject (mutate { backend = "vivado"; });
  };
in assert builtins.all (x: x) (builtins.attrValues checks);
   assert generated.manifest.clocks.sys_clk.rateHz == 100000000;
   assert builtins.length generated.manifest.pins == 50;
   { inherit checks generated; }
