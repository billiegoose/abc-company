{ lib }:
let
  inherit (import ../lib { inherit lib; }) evalMachine generateMachine;
  fixture = import ../machines/additive-fixture.nix { inherit lib; };
  project = top: plan: generateMachine { inherit top plan; };
  generated = builtins.mapAttrs (prefix: project (lib.toLower prefix)) fixture.plans;
  abc = fixture.plans.ABC;
  rejects = f: !(builtins.tryEval (builtins.deepSeq f true)).success;
  change = module: evalMachine (fixture.modules.ABC ++ [ module ]);
  replace = name: component: { components.${name} = lib.mkForce component; };
  a = abc.components.a;
  b = abc.components.b;
  c = abc.components.c;
  endpoint = instance: port: { inherit instance port; };
  link = from: to: { inherit from to; };
  # Add a return path without changing the reviewed fixture itself.
  feedback = protocol: let
    p = direction: register: a.ports.data_out // { inherit direction register protocol; };
    reg = name: builtins.head (builtins.filter (r: r.name == "data_out") a.registers) // { inherit name; };
    adapter = component: component // { kind = "integration"; integration = [ "protocol" ]; };
  in change {
    components.a = lib.mkForce (adapter (a // { ports = a.ports // { feedback = p "input" "feedback_q"; }; registers = a.registers ++ [ (reg "feedback_q") ]; }));
    components.c = lib.mkForce (adapter (c // { ports = c.ports // { feedback = p "output" "feedback_q"; }; registers = c.registers ++ [ (reg "feedback_q") ]; }));
    links.CA = link (endpoint "u_c" "feedback") (endpoint "u_a" "feedback");
  };
  # Synthetic vector/reset and netlist contract: not qualified component RTL.
  init = { kind = "reset"; bits = "0000"; };
  reset = { kind = "synchronous"; active = "low"; release = "synchronous"; };
  clk = { rateHz = 50000000; edge = "falling"; port = "clock"; reset = reset // { port = "rst_n"; }; };
  p = direction: register: { inherit direction register; width = 4; clock = "local"; protocol = "registered-vector-v1"; initialization = init; };
  r = name: { inherit name; width = 4; clock = "local"; initialization = init; };
  component = name: ports: registers: sources: {
    identity = { vendor = "anana"; library = "generation-test"; inherit name; version = "1"; };
    clocks.local = clk;
    inherit ports registers;
    views.rtl = { top = name; format = "verilog"; inherit sources; backends = [ "openxc7" ]; parameters = { N = 4; FLAG = true; MODE = "test"; }; };
  };
  source = component "source" { q = p "output" "q"; } [ (r "q") ] [ "common.v" "source.v" ];
  sink = (component "sink" { d = p "input" "sampled"; q = p "output" "q"; } [ (r "sampled") (r "q") ] [ "common.v" "sink.v" ]) // {
    kind = "integration"; integration = [ "external" ]; qualification = [ "test.external" ];
  };
  synthetic = {
    backend = "openxc7";
    platform = { part = "test"; pins = builtins.mapAttrs (_: packagePin: { inherit packagePin; ioStandard = "LVCMOS33"; }) { clock = "P1"; reset = "P2"; d0 = "P3"; d1 = "P4"; d2 = "P5"; d3 = "P6"; }; };
    domains.main = { inherit (clk) rateHz edge; reset = reset // { signal = "reset"; }; };
    clockPins.main = { pad = "clock"; port = "clk"; };
    resetPins.reset = reset // { pad = "reset"; port = "reset_n"; };
    components = { inherit source sink; };
    instances = { a = { component = "source"; view = "rtl"; clocks.local = "main"; parameters.N = 4; }; b = { component = "sink"; view = "rtl"; clocks.local = "main"; }; };
    links.AB = link (endpoint "a" "q") (endpoint "b" "d");
    pinBindings.data = { endpoint = endpoint "b" "q"; pads = [ "d0" "d1" "d2" "d3" ]; mode = "external"; };
  };
  vector = project "vector_top" (evalMachine [ synthetic ]);
  netlist = project "netlist_top" (evalMachine [ synthetic (replace "sink" (sink // {
    views.rtl = { top = "sink"; format = "yosys-json"; sources = [ "sink.json" ]; backends = [ "openxc7" ]; };
  })) ]);
  checks = {
    deterministic = lib.all (prefix: generated.${prefix}.files == (project (lib.toLower prefix) (evalMachine (lib.reverseList fixture.modules.${prefix}))).files) (builtins.attrNames generated);
    fixtureRequirements = generated.ABC.manifest.qualification == abc.qualification;
    noPhysicalClaim = generated.ABC.manifest.status == "logical-unbound" && !(generated.ABC.manifest ? ownership);
    ownership = abc.ownership == builtins.fromJSON (builtins.readFile ../../platform/fpgatool/experiments/additive/ownership.example.json);
    missingDriver = rejects (project "abc" (change { links = lib.mkForce { inherit (abc.links) BC; }; }));
    duplicateDriver = rejects (project "abc" (change { links.duplicate = abc.links.AB; }));
    conflictingPin = rejects (project "abc" (change { pinBindings.c_out = lib.mkForce (abc.pinBindings.c_out // { pads = [ "led1" ]; }); }));
    incompatibleBinding = rejects (project "abc" (change { instances.u_b = lib.mkForce { component = "b"; view = "missing"; clocks.sys_clk = "sys_clk"; }; }));
    invalidFeedback = rejects (project "abc" (feedback "custom-v1"));
    registeredFeedback = (project "abc" (feedback "registered-sample-v1")).manifest.bindings.u_a.feedback == (project "abc" (feedback "registered-sample-v1")).manifest.bindings.u_c.feedback;
    forgedView = rejects (project "abc" (abc // { instances = abc.instances // { u_a = abc.instances.u_a // { selectedView = abc.instances.u_a.selectedView // { top = "other"; }; }; }; }));
    forgedLinks = rejects (project "abc" (abc // { links = {}; }));
    topCollision = rejects (project "layer_a" abc);
    vector = vector.manifest.topPorts.data == { direction = "output"; width = 4; } && map (p: p.port) vector.manifest.pins == [ "clk" "reset_n" "data[0]" "data[1]" "data[2]" "data[3]" ];
    internalNet = vector.manifest.bindings.a.q == vector.manifest.bindings.b.d && builtins.length vector.manifest.nets == 1;
    reset = vector.manifest.bindings.a.rst_n == "reset_n" && vector.manifest.bindings.b.clock == "clk" && vector.manifest.clocks.main.edge == "falling";
    parameters = vector.manifest.views.a.parameters == { N = 4; FLAG = true; MODE = "test"; };
    sourceOrder = map (r: r.path) vector.manifest.sources == [ "common.v" "source.v" "sink.v" ];
    conflictingOrder = rejects (project "vector_top" (evalMachine [ synthetic
      (replace "source" (source // { views.rtl = source.views.rtl // { sources = [ "common.v" "source.v" ]; }; }))
      (replace "sink" (sink // { views.rtl = sink.views.rtl // { sources = [ "source.v" "common.v" ]; }; })) ]));
    netlist = netlist.manifest.netlists == [ { path = "sink.json"; format = "yosys-json"; } ] && map (r: r.path) netlist.manifest.sources == [ "common.v" "source.v" ];
    competingModule = rejects (project "vector_top" (evalMachine [ synthetic (replace "sink" (sink // { views.rtl = sink.views.rtl // { top = "source"; }; })) ]));
    invalidParameterLiteral = rejects (project "vector_top" (evalMachine [ synthetic { instances.a.parameters.MODE = "bad\nstring"; } ]));
    externalInput = let
      inputOnly = sink // { ports = { inherit (sink.ports) d; }; registers = [ (r "sampled") ]; };
      plan = evalMachine [ (synthetic // {
        components = { sink = inputOnly; };
        instances = { inherit (synthetic.instances) b; };
        links = {};
        pinBindings.data = synthetic.pinBindings.data // { endpoint = endpoint "b" "d"; };
      }) ];
      result = project "input_top" plan;
    in result.manifest.topPorts.data == { direction = "input"; width = 4; } && result.manifest.bindings.b.d == "data";
    unsupportedFormat = rejects (project "vector_top" (evalMachine [ synthetic (replace "sink" (sink // { views.rtl = sink.views.rtl // { format = "pipelinec"; }; })) ]));
    unsafeConstraint = rejects (project "vector_top" (evalMachine [ synthetic { platform = lib.mkForce (synthetic.platform // { pins = synthetic.platform.pins // { clock = { packagePin = "P1; bad"; ioStandard = "LVCMOS33"; }; }; }); } ]));
  };
in builtins.deepSeq (builtins.mapAttrs (name: pass: if pass then true else throw "machine generation test failed: ${name}") checks) { inherit generated vector; checks = builtins.attrNames checks; }
