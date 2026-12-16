{ lib }:
let
  inherit (lib) all concatMap mapAttrs mapAttrsToList unique;
  values = builtins.attrValues;
  names = builtins.attrNames;
  sort = lib.sort builtins.lessThan;
  distinct = xs: builtins.length xs == builtins.length (unique xs);
  require = ok: message: if ok then true else throw "FPGA machine: ${message}";
  check = checks: all (x: x) checks;
  lookup = attrs: key: context: attrs.${key} or (throw "FPGA machine: ${context}: unknown ${key}");
  validName = n: builtins.match "[A-Za-z_][A-Za-z0-9_-]*" n != null;
  validHdlNames = attrs: all (n: builtins.match "[A-Za-z_][A-Za-z0-9_]*" n != null) (names attrs);
  validNames = attrs: all validName (names attrs);
  sourcePath = p: !builtins.hasContext p && all (part: part != "" && part != "." && part != "..") (lib.splitString "/" p);
  validResetRelease = reset: reset.kind != "synchronous" || reset.release == "synchronous";
  validInit = init: width: clock:
    (if init.kind == "unspecified" then init.bits == null else init.bits != null && builtins.stringLength init.bits == width)
    && (init.kind != "reset" || (clock != null && clock.reset.kind != "none"));
  placement = import ./placement.nix { inherit lib; };
  direct = p: builtins.elem p.protocol [ "registered-sample-v1" "registered-vector-v1" ];
  userIoProtocol = p: let
    widths = { "switch-mask-v1" = 16; "debounced-level-v1" = 1;
      "display-pattern-v1" = 32; "active-high-led-v1" = 16;
      "active-low-digit-v1" = 4; "active-low-segment-v1" = 8; };
  in if builtins.hasAttr p.protocol widths then
    p.width == widths.${p.protocol} && (if p.protocol == "debounced-level-v1" then p.clock != null else p.clock == null)
    && (!(builtins.elem p.protocol [ "active-high-led-v1" "active-low-digit-v1" "active-low-segment-v1" ]) || p.direction == "output")
  else true;
  # Versioned ANANA user-I/O definitions have fixed interface semantics. A
  # protocol marker is not permission to rename their ports or claim another
  # latency. Other integration libraries retain their extensible protocols.
  userIoDefinitions = values (import ../../hardware/components/user-io/components.nix);
  validUserIo = key: c:
    if c.identity.vendor != "anana" || c.identity.library != "user-io" then true
    else let
      matches = builtins.filter (expected: expected.identity == c.identity) userIoDefinitions;
      expected = builtins.head matches;
    in check [
      (require (builtins.length matches == 1) "${key}: unknown versioned user-I/O component")
      (require (c.ports == expected.ports) "${key}: unsupported user-I/O interface")
      (require (c.latency == expected.latency) "${key}: missing or incompatible user-I/O latency contract")
      (require (c.clocks == expected.clocks && c.registers == expected.registers &&
        c.kind == expected.kind && c.integration == expected.integration)
        "${key}: incompatible user-I/O clock, state or integration contract")
    ];
  evalMachine = modules:
    let
      cfg = (lib.evalModules { modules = [ ../schemas/machine.nix ] ++ modules; }).config;
      inherit (cfg) components domains instances links pinBindings clockPins resetPins;
      platform = if cfg.board == null then cfg.platform else
        let board = (import ../boards.nix { inherit lib; }).${cfg.board};
        in ((import ./boards.nix { inherit lib; }).machineBoard board).platform // { coordinateSystems = {}; };
      definitions = lib.groupBy (c: builtins.toJSON c.identity) (values components);
      validComponent = key: c: let
        registers = builtins.listToAttrs (map (r: { inherit (r) name; value = r; }) c.registers);
      in check (
        [ (require (all validNames [ c.views c.clocks ] && validHdlNames c.ports) "${key}: invalid local name")
          (require (if c.kind == "integration" then c.qualification != [] && c.integration != [] && distinct c.integration else c.integration == []) "${key}: integration requires named capabilities and qualification requirements")
          (require (if builtins.length (names c.clocks) > 1 then c.clockInteraction == "independent" || (c.clockInteraction == "integration" && builtins.elem "cdc" c.integration) else c.clockInteraction == null) "${key}: multiple clock domains require explicit independence or CDC integration")
          (require (c.views != {}) "${key}: no implementation views")
          (validUserIo key c)
          (require (all (n: builtins.hasAttr n c.ports && c.ports.${n}.direction == "output" &&
            (if c.latency.${n}.kind == "combinational" then c.latency.${n}.cycles == 0 else c.latency.${n}.cycles > 0)) (names c.latency)) "${key}: invalid latency contract")
          (require (distinct (map (r: r.name) c.registers)) "${key}: duplicate register")
          (require (distinct (map (p: p.register) (builtins.filter (p: p.register != null) (values c.ports)))) "${key}: multiple ports bind one register")
          (require (distinct (map (clock: clock.port) (values c.clocks) ++
            map (clock: clock.reset.port) (builtins.filter (clock: clock.reset.port != null) (values c.clocks)) ++ names c.ports)) "${key}: overlapping HDL ports") ]
        ++ mapAttrsToList (n: g: placement.validate platform true (role: lookup c.placementRoles role key) "${key}.${n}" g) c.placement.groups
        ++ mapAttrsToList (v: view: require (view.sources != [] && distinct view.sources && all sourcePath view.sources && view.backends != [] && distinct view.backends && validHdlNames view.parameters &&
          (view.format != "yosys-json" || view.backends == [ "openxc7" ]) &&
          (view.format != "vivado-dcp" || view.backends == [ "vivado" ]) &&
          (!(builtins.elem view.format [ "yosys-json" "vivado-dcp" ]) || view.parameters == {})) "${key}.${v}: empty or duplicate source/backend") c.views
        ++ mapAttrsToList (n: clock: require (if clock.reset.kind == "none" then clock.reset.port == null && clock.reset.active == null && clock.reset.release == null else clock.reset.port != null && clock.reset.active != null && clock.reset.release != null && validResetRelease clock.reset) "${key}.${n}: incomplete reset contract") c.clocks
        ++ map (r: check [
          (require (builtins.hasAttr r.clock c.clocks) "${key}.${r.name}: unknown register clock ${r.clock}")
          (require (validInit r.initialization r.width c.clocks.${r.clock}) "${key}.${r.name}: invalid register initialization")
        ]) c.registers
        ++ mapAttrsToList (n: p: let
          context = "${key}.${n}";
          clk = if p.clock == null then null else lookup c.clocks p.clock context;
          reg = if p.register == null then null else lookup registers p.register context;
          init = p.initialization;
        in check [
          (require (userIoProtocol p) "${context}: unsupported user-I/O interface")
          (require (p.clock == null || builtins.hasAttr p.clock c.clocks) "${context}: unknown clock")
          (require (if reg == null then init.kind == "unspecified" else reg.width == p.width && reg.clock == p.clock && reg.initialization == init) "${context}: incompatible register binding")
          (require (!direct p || (p.clock != null && p.register != null)) "${context}: registered port requires clock and register")
          (require (p.protocol != "registered-sample-v1" || (p.width == 1 && clk.edge == "rising" && clk.reset.kind == "none" && init.kind == "power-up" && init.bits == "0")) "${context}: legacy sample contract must be one bit, rising edge, no reset, zero power-up")
          (require (validInit init p.width clk) "${context}: invalid initialization/reset vector")
        ]) c.ports);
      resolved = mapAttrs (n: instance:
        let
          component = lookup components instance.component n;
          view = lookup component.views instance.view n;
          compatible = local: clock:
            let d = lookup domains (lookup instance.clocks local n) n;
            in require (d.rateHz == clock.rateHz && d.edge == clock.edge &&
              (if clock.reset.kind == "none" then d.reset == null else d.reset != null && d.reset.kind == clock.reset.kind && d.reset.active == clock.reset.active && d.reset.release == clock.reset.release)) "${n}.${local}: incompatible clock/reset domain";
        in assert require (names instance.clocks == names component.clocks) "${n}: incomplete or extra clock bindings";
           assert check (mapAttrsToList compatible component.clocks);
           assert require (builtins.elem cfg.backend view.backends) "${n}: incompatible backend view";
           assert require (all (p: builtins.hasAttr p view.parameters && builtins.typeOf instance.parameters.${p} == builtins.typeOf view.parameters.${p}) (names instance.parameters)) "${n}: unknown or mistyped elaboration parameter";
           instance // { inherit (component) identity kind integration clockInteraction ports registers qualification placementRoles placement; selectedView = view // { parameters = view.parameters // instance.parameters; }; } // lib.optionalAttrs (component.latency != {}) { inherit (component) latency; }
      ) instances;
      endpoint = ref: let i = lookup resolved ref.instance "endpoint"; p = lookup i.ports ref.port ref.instance;
        in p // { inherit (ref) instance port; integration = i.integration; domain = if p.clock == null then null else i.clocks.${p.clock}; };
      epKey = p: builtins.toJSON [ p.instance p.port ];
      regKey = p: builtins.toJSON [ p.instance p.register ];
      connected = mapAttrs (n: link: let from = endpoint link.from; to = endpoint link.to;
        in assert require (from.direction == "output" && to.direction == "input") "${n}: expected output to input";
           assert require (from.width == to.width && from.protocol == to.protocol) "${n}: incompatible width/protocol";
           assert require (from.domain == to.domain) "${n}: CDC requires an explicit integration component";
           assert require (from.initialization == to.initialization) "${n}: incompatible initialization/reset contract";
           assert require (direct from || builtins.elem "protocol" (from.integration ++ to.integration)) "${n}: unsupported protocol requires an integration component";
           { inherit from to; }) links;
      # A protocol integration marker does not establish registered feedback.
      # Reject every cycle containing a link without the direct registered ABI.
      reaches = target: visited: node: node == target ||
        (!(builtins.elem node visited) && lib.any (l:
          l.from.instance == node && reaches target (visited ++ [ node ]) l.to.instance
        ) (values connected));
      validCycles = all (l: direct l.from || !(reaches l.from.instance [] l.to.instance)) (values connected);
      physicalPins = mapAttrs (n: binding: let p = endpoint binding.endpoint;
        in assert require (all (pad: let pin = lookup platform.pins pad n; in pin.direction == null || pin.direction == p.direction) binding.pads) "${n}: unsupported external pin direction";
           assert require (builtins.length binding.pads == p.width) "${n}: external pin width mismatch";
           assert require (if binding.mode == "observation" then p.direction == "output" && direct p else builtins.elem "external" p.integration) "${n}: external interface requires integration component or explicit registered observation";
           { endpoint = p; inherit (binding) pads mode; }) pinBindings;
      pinInputs = map (b: b.endpoint) (builtins.filter (b: b.endpoint.direction == "input") (values physicalPins));
      sinks = map (l: l.to) (values connected) ++ pinInputs;
      launches = map (l: l.from) (values connected);
      registeredKeys = xs: map regKey (builtins.filter (p: p.register != null) xs);
      inputs = concatMap (n: map (p: epKey { instance = n; port = p; }) (names (lib.filterAttrs (_: p: p.direction == "input") resolved.${n}.ports))) (names resolved);
      pads = concatMap (b: b.pads) (values physicalPins) ++ map (b: b.pad) (values clockPins ++ values resetPins);
      topPorts = names physicalPins ++ map (b: b.port) (values clockPins ++ values resetPins);
      resetSignals = unique (map (d: d.reset.signal) (builtins.filter (d: d.reset != null) (values domains)));
      plan = { version = 2; inherit platform; inherit (cfg) backend domains components links pinBindings clockPins resetPins placement; instances = resolved;
        qualification = sort (unique (cfg.qualification ++ concatMap (i: i.qualification) (values resolved))); };
    in
    assert require ((cfg.board == null) != (cfg.platform == null)) "select exactly one registered board or explicit platform";
    assert require (all validNames [ components domains links platform.pins clockPins resetPins ] && all validHdlNames [ instances pinBindings ]) "invalid machine identifier";
    assert check (mapAttrsToList (n: g: placement.validate platform false (ref: lookup (lookup resolved ref.instance n).placementRoles ref.role n) n g) cfg.placement.groups);
    assert require (instances != {}) "empty machine";
    assert require (all (cs: all (c: c == builtins.head cs) cs) (values definitions)) "conflicting component identity";
    assert check (mapAttrsToList validComponent components);
    assert require (distinct (map (d: d.reset.signal) (builtins.filter (d: d.reset != null) (values domains)))) "reset distribution across domains requires explicit integration";
    assert check (mapAttrsToList (n: d: require (d.reset == null || validResetRelease d.reset) "${n}: incompatible reset kind and release") domains);
    assert require (names clockPins == names domains && names resetPins == sort resetSignals) "missing or extra clock/reset source pin";
    assert check (mapAttrsToList (n: d: require (d.reset == null || (builtins.removeAttrs resetPins.${d.reset.signal} [ "pad" "port" ]) == (builtins.removeAttrs d.reset [ "signal" ])) "${n}: external reset source contract mismatch") domains);
    assert require (platform.oscillators == {} || (names domains == names platform.oscillators &&
      all (n: let o = platform.oscillators.${n}; d = domains.${n}; in
        clockPins.${n}.pad == o.pad && d.rateHz == o.rateHz && d.edge == o.edge && d.reset == null &&
        platform.pins.${o.pad}.direction == "input") (names domains))) "unsupported platform clock source or generation";
    assert require (distinct (map (p: p.packagePin) (values platform.pins))) "duplicate platform package pin";
    assert require (all (p: builtins.hasAttr p platform.pins) pads && distinct pads && distinct topPorts) "conflicting or unknown board pin ownership";
    assert require validCycles "feedback requires an explicit registered contract on every cycle link";
    assert require (sort (map epKey sinks) == sort inputs && distinct (registeredKeys sinks)) "each input and capture register requires exactly one driver";
    assert require (distinct (map epKey (launches ++ map (b: b.endpoint) (builtins.filter (b: b.mode == "external" && b.endpoint.direction == "output") (values physicalPins)))) && distinct (registeredKeys launches)) "fanout requires explicit integration component with separate launch registers";
    assert require (distinct (map (b: epKey b.endpoint) (values physicalPins)) && distinct (registeredKeys (map (b: b.endpoint) (values physicalPins)))) "duplicate external endpoint/register";
    builtins.deepSeq plan plan;
in { inherit evalMachine; }
