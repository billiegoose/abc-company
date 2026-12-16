{ lib }:
let
  inherit (import ../lib/hardware.nix { inherit lib; }) evalMachine;
  fixture = import ../machines/additive-fixture.nix { inherit lib; };
  base = fixture.plans.ABC;
  rejects = modules: !(builtins.tryEval (builtins.deepSeq (evalMachine modules) true)).success;
  fault = module: fixture.modules.ABC ++ [ module ];
  replace = name: value: fault { components.${name} = lib.mkForce value; };
  b = base.components.b;
  a = base.components.a;
  replacePort = changes: replace "b" (b // { ports = b.ports // { data_in = b.ports.data_in // changes; }; });
  # A synthetic logical contract, not an implemented or qualified CDC circuit.
  init = { kind = "reset"; bits = "00000000"; };
  reset = { kind = "synchronous"; active = "high"; release = "synchronous"; };
  clock = rateHz: port: resetPort: { inherit rateHz port; edge = "rising"; reset = reset // { port = resetPort; }; };
  port = direction: clock: register: { inherit direction clock register; width = 8; protocol = "registered-vector-v1"; initialization = init; };
  reg = name: clock: { inherit name clock; width = 8; initialization = init; };
  component = name: kind: clocks: ports: registers: {
    identity = { vendor = "anana"; library = "schema-tests"; inherit name; version = "1"; };
    inherit kind clocks ports registers;
    integration = if kind == "integration" then [ "cdc" "protocol" "external" ] else [];
    clockInteraction = if kind == "integration" then "integration" else null;
    views.rtl = { top = name; format = "verilog"; sources = [ "test/a.v" "test/b.v" ]; backends = [ "openxc7" ]; parameters = { N = 8; MODE = "test"; }; };
    qualification = [ "schema-only" ];
  };
  src = component "source" "logic" { slow = clock 50000000 "clk" "rst"; }
    { out = port "output" "slow" "q"; } [ (reg "q" "slow") ];
  bridge = component "bridge" "integration" { rx = clock 50000000 "rx_clk" "rx_rst"; tx = clock 100000000 "tx_clk" "tx_rst"; }
    { "in" = port "input" "rx" "sample"; out = port "output" "tx" "q"; } [ (reg "sample" "rx") (reg "q" "tx") ];
  dst = component "sink" "logic" { fast = clock 100000000 "clk" "rst"; }
    { "in" = port "input" "fast" "sample"; } [ (reg "sample" "fast") ];
  endpoint = instance: port: { inherit instance port; };
  link = from: to: { inherit from to; };
  instance = component: clocks: { inherit component clocks; view = "rtl"; };
  domain = rateHz: signal: { inherit rateHz; edge = "rising"; reset = reset // { inherit signal; }; };
  board = {
    backend = "openxc7";
    platform = { part = "test-part"; pins = builtins.mapAttrs (_: packagePin: { inherit packagePin; ioStandard = "LVCMOS33"; }) { c1 = "P1"; c2 = "P2"; r1 = "P3"; r2 = "P4"; data = "P5"; }; };
    domains = { d1 = domain 50000000 "r1"; d2 = domain 100000000 "r2"; };
    clockPins = { d1 = { pad = "c1"; port = "clock1"; }; d2 = { pad = "c2"; port = "clock2"; }; };
    resetPins = { r1 = reset // { pad = "r1"; port = "reset1"; }; r2 = reset // { pad = "r2"; port = "reset2"; }; };
  };
  sourceModule = { components.src = src; instances.s = (instance "src" { slow = "d1"; }) // { parameters.N = 8; }; };
  bridgeModule = { components.bridge = bridge; instances.x = instance "bridge" { rx = "d1"; tx = "d2"; }; };
  sinkModule = { components.dst = dst; instances.t = instance "dst" { fast = "d2"; }; };
  wiring = { links = { A = link (endpoint "s" "out") (endpoint "x" "in"); B = link (endpoint "x" "out") (endpoint "t" "in"); }; };
  multi = [ board sourceModule bridgeModule sinkModule wiring ];
  good = evalMachine multi;
  bad = module: rejects (multi ++ [ module ]);
  # Same-rate distinct domains are still different clock/reset identities.
  sameRate = board // { domains.d2 = domain 50000000 "r2"; domains.d1 = board.domains.d1; };
  sameSink = dst // { clocks.fast = clock 50000000 "clk" "rst"; };
  sameBridge = bridge // { clocks = bridge.clocks // { tx = clock 50000000 "tx_clk" "tx_rst"; }; };
  # Direct links are not authorized by an integration marker on either endpoint.
  directCross = { links.B = link (endpoint "x" "out") (endpoint "t" "in"); links.A = wiring.links.A; };
  wideSink = dst // {
    ports."in" = dst.ports."in" // { width = 4; initialization.bits = "0000"; };
    registers = [ ((reg "sample" "fast") // { width = 4; initialization.bits = "0000"; }) ];
  };
  differentInit = dst // {
    ports."in" = dst.ports."in" // { initialization.bits = "11111111"; };
    registers = [ ((reg "sample" "fast") // { initialization.bits = "11111111"; }) ];
  };
  externalBridge = bridge // { ports = bridge.ports // {
    external = { direction = "input"; width = 1; clock = null; register = null; protocol = "async-pin-v1"; initialization = { kind = "unspecified"; bits = null; }; };
  }; };
  external = multi ++ [ {
    components.bridge = lib.mkForce externalBridge;
    pinBindings.rx = { endpoint = endpoint "x" "external"; pads = [ "data" ]; mode = "external"; };
  } ];
  group = { kind = "proximity"; members = [ "launch" ]; enforcement = "required";
    footprint = { coordinateSystem = "test-grid"; maxWidth = 2; maxHeight = 3; }; };
  placedSource = src // { placementRoles.launch = "logic"; placement.groups.local = group; };
  placedBoard = board // { platform = board.platform // { coordinateSystems.test-grid.resourceClasses = [ "logic" ]; }; };
  placed = [ placedBoard (sourceModule // { components.src = placedSource; }) bridgeModule sinkModule wiring ];
  crossGroup = group // { members = [ { instance = "s"; role = "launch"; } ]; };
  # Unbound registers must name an existing clock independently of init mode.
  internalRegister = clockName: initialization: {
    components.src = lib.mkForce (src // {
      registers = src.registers ++ [ { name = "internal"; width = 8; clock = clockName; inherit initialization; } ];
    });
  };
  powerUpInit = { kind = "power-up"; bits = "00000000"; };
  unspecifiedInit = { kind = "unspecified"; bits = null; };
  # The unused domain and its pin agree; only reset semantics can reject it.
  unusedDomain = release: {
    platform = lib.mkForce (board.platform // { pins = board.platform.pins // {
      c3 = { packagePin = "P6"; ioStandard = "LVCMOS33"; };
      r3 = { packagePin = "P7"; ioStandard = "LVCMOS33"; };
    }; });
    domains.d3 = (domain 25000000 "r3") // { reset = reset // { signal = "r3"; inherit release; }; };
    clockPins.d3 = { pad = "c3"; port = "clock3"; };
    resetPins.r3 = reset // { pad = "r3"; port = "reset3"; inherit release; };
  };
  checks = {
    internalRegisterValid = builtins.all (initialization:
      builtins.length (evalMachine (multi ++ [ (internalRegister "slow" initialization) ])).instances.s.registers == 2
    ) [ powerUpInit unspecifiedInit init ];
    unknownRegisterClockPowerUp = bad (internalRegister "missing" powerUpInit);
    unknownRegisterClockUnspecified = bad (internalRegister "missing" unspecifiedInit);
    unknownRegisterClockReset = bad (internalRegister "missing" init);
    unusedDomainValid = (evalMachine (multi ++ [ (unusedDomain "synchronous") ])).domains.d3.reset.release == "synchronous";
    unusedDomainInvalidReset = bad (unusedDomain "asynchronous");
    placementLocal = (evalMachine placed).instances.s.placement.groups.local.members == [ "launch" ];
    placementMachine = (evalMachine (placed ++ [ { placement.groups.global = crossGroup; } ])).placement.groups.global.members == crossGroup.members;
    placementOrder = evalMachine placed == evalMachine (lib.reverseList placed);
    placementUnknownRole = rejects (placed ++ [ { components.src = lib.mkForce (placedSource // { placement.groups.local = group // { members = [ "missing" ]; }; }); } ]);
    placementUnknownGrid = rejects (placed ++ [ { placement.groups.global = crossGroup // { footprint.coordinateSystem = "missing"; footprint.maxWidth = 2; footprint.maxHeight = 3; }; } ]);
    placementClass = rejects (placed ++ [ { components.src = lib.mkForce (placedSource // { placementRoles.launch = "dsp"; }); } ]);
    placementConflict = rejects (placed ++ [ { placement.groups.global = crossGroup; } { placement.groups.global = crossGroup; } ]);
    placementBounds = rejects (placed ++ [ { placement.groups.global = crossGroup // { footprint = group.footprint // { maxWidth = 0; }; }; } ]);
    placementAbsoluteLocal = rejects (placed ++ [ { components.src = lib.mkForce (placedSource // { placement.groups.local = { kind = "fixed"; members = [ "launch" ]; enforcement = "required"; sites = [ "X1Y2" ]; }; }); } ]);

    ownership = base.ownership == builtins.fromJSON (builtins.readFile ../../platform/fpgatool/experiments/additive/ownership.example.json);
    prefixes = fixture.plans.A.order == [ "a" ] && fixture.plans.A.ownership.interfaces == {} && fixture.plans.AB.order == [ "a" "b" ] && builtins.attrNames fixture.plans.AB.ownership.interfaces == [ "AB" ];
    order = builtins.all (modules: evalMachine modules == evalMachine (lib.reverseList modules)) (builtins.attrValues fixture.modules ++ [ multi ]);
    qualification = base.qualification == [ "fixture.ab-handoff" "fixture.bc-handoff" "fixture.counter" "fixture.route" "fixture.rtl" "fixture.timing" ];
    duplicateInstance = rejects (fault { instances.u_b = { component = "b"; view = "rtl"; clocks.sys_clk = "sys_clk"; }; });
    conflictingIdentity = rejects (replace "b" (b // { identity = a.identity; }));
    linkWidth = bad { components.dst = lib.mkForce wideSink; };
    linkInitialization = bad { components.dst = lib.mkForce differentInit; };
    external = (evalMachine external).pinBindings.rx.mode == "external";
    externalWithoutCapability = rejects (multi ++ [ { components.bridge = lib.mkForce (externalBridge // { integration = [ "cdc" "protocol" ]; }); pinBindings.rx = { endpoint = endpoint "x" "external"; pads = [ "data" ]; mode = "external"; }; } ]);
    resetSource = bad { resetPins.r1 = lib.mkForce (board.resetPins.r1 // { active = "low"; }); };
    undeclaredClockInteraction = bad { components.bridge = lib.mkForce (bridge // { clockInteraction = null; }); };
    viewSelection = (evalMachine (multi ++ [ {
      components.src = lib.mkForce (src // { views = src.views // { alternative = src.views.rtl // { top = "alternative"; parameters = {}; }; }; });
      instances.s = lib.mkForce ((instance "src" { slow = "d1"; }) // { view = "alternative"; });
    } ])).instances.s.selectedView.top == "alternative";
    badSource = bad { components.src = lib.mkForce (src // { views.rtl = src.views.rtl // { sources = [ "../escape.v" ]; }; }); };
    wrongNetlistFormat = bad { components.src = lib.mkForce (src // { views.rtl = src.views.rtl // { format = "vivado-dcp"; parameters = {}; }; }); };
    width = rejects (replacePort { width = 2; });
    register = rejects (replacePort { register = "absent"; });
    initialization = rejects (replacePort { initialization.bits = "1"; });
    clocks = rejects (replace "b" (b // { clocks.sys_clk = b.clocks.sys_clk // { rateHz = 1; }; }));
    missingInput = rejects (fault { links = lib.mkForce { inherit (base.links) BC; }; });
    multipleDrivers = rejects (fault { links.duplicate = base.links.AB; });
    fanout = rejects (fault { links.BC = lib.mkForce (base.links.BC // { from = base.links.AB.from; }); });
    pinCollision = rejects (fault { pinBindings.c_out = lib.mkForce (base.pinBindings.c_out // { pads = [ "led1" ]; }); });
    unknownEndpoint = rejects (fault { links.AB = lib.mkForce (base.links.AB // { from = endpoint "absent" "out"; }); });
    backend = bad { backend = lib.mkForce "vivado"; };
    parameter = bad { instances.s = lib.mkForce (sourceModule.instances.s // { parameters.N = "8"; }); };
    unknownParameter = bad { instances.s = lib.mkForce (sourceModule.instances.s // { parameters.BAD = 1; }); };
    sourceOrder = good.instances.x.selectedView.sources == [ "test/a.v" "test/b.v" ] && good.instances.s.selectedView.parameters == { N = 8; MODE = "test"; };
    multipleClocks = good.instances.x.clocks == { rx = "d1"; tx = "d2"; };
    reset = bad { domains.d1 = lib.mkForce (board.domains.d1 // { reset = board.domains.d1.reset // { active = "low"; }; }); };
    resetRelease = bad { domains.d1 = lib.mkForce (board.domains.d1 // { reset = board.domains.d1.reset // { release = "asynchronous"; }; }); };
    resetSharing = bad { domains.d2 = lib.mkForce (board.domains.d2 // { reset = board.domains.d1.reset; }); resetPins = lib.mkForce { inherit (board.resetPins) r1; }; };
    sameRateCDC = rejects [ sameRate sourceModule (bridgeModule // { components.bridge = sameBridge; instances.x = instance "bridge" { rx = "d1"; tx = "d1"; }; }) (sinkModule // { components.dst = sameSink; }) directCross ];
    unqualifiedIntegration = bad { components.bridge = lib.mkForce (bridge // { qualification = []; }); };
    unsupportedProtocol = rejects [ board (sourceModule // { components.src = src // { ports.out = src.ports.out // { protocol = "custom-v1"; }; }; }) (sinkModule // { components.dst = sameSink // { clocks.fast = clock 50000000 "clk" "rst"; ports."in" = sameSink.ports."in" // { protocol = "custom-v1"; }; }; instances.t = instance "dst" { fast = "d1"; }; }) { links.A = link (endpoint "s" "out") (endpoint "t" "in"); } ];
    missingResetPin = bad { resetPins = lib.mkForce { inherit (board.resetPins) r1; }; };
    invalidExternalWidth = rejects (fault { pinBindings.c_out = lib.mkForce (base.pinBindings.c_out // { pads = [ "led2" "led1" ]; }); });
  };
in
builtins.deepSeq (lib.mapAttrs (name: pass: if pass then true else throw "hardware contract test failed: ${name}") checks) (builtins.attrNames checks)
