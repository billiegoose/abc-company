# Pure, versioned logical integration projection. No tools or physical claims.
{ lib }:
{ plan, top, componentElaboration ? false }:
let
  inherit (lib) concatMap mapAttrs mapAttrsToList unique;
  inherit (builtins) attrNames attrValues;
  require = ok: message: if ok then true else throw "FPGA generation: ${message}";
  # Re-evaluate authored fields instead of trusting a serialized resolved view.
  authored = {
    inherit (plan) backend platform domains components links pinBindings clockPins resetPins placement qualification;
    instances = mapAttrs (_: i: { inherit (i) component view clocks parameters; }) plan.instances;
  };
  machine = (import ./hardware.nix { inherit lib; }).evalMachine [ authored ];
  inherit (machine) instances domains clockPins resetPins pinBindings links platform;
  ep = ref: instances.${ref.instance}.ports.${ref.port};
  key = ref: builtins.toJSON [ ref.instance ref.port ];
  endpoint = instance: port: { inherit instance port; };
  findPin = ref: lib.findFirst (n: key pinBindings.${n}.endpoint == key ref) null (attrNames pinBindings);
  findDriver = ref: lib.findFirst (l: key l.to == key ref) null (attrValues links);
  # Every unobserved output gets a distinct internal wire, including unused ones.
  outputs = concatMap (instance: map (port: endpoint instance port)
    (attrNames (lib.filterAttrs (_: p: p.direction == "output") instances.${instance}.ports))) (attrNames instances);
  internal = builtins.filter (ref: findPin ref == null) outputs;
  topPorts = (mapAttrs (_: _: { direction = "input"; width = 1; })
    (builtins.listToAttrs (map (b: { name = b.port; value = b; }) (attrValues clockPins ++ attrValues resetPins))))
    // mapAttrs (_: b: { inherit (ep b.endpoint) direction width; }) pinBindings;
  # Clock/reset ports first, then sorted data ports: stable positional fixture ABI.
  portOrder = map (b: b.port) (attrValues clockPins ++ attrValues resetPins) ++ attrNames pinBindings;
  netName = index: "machine_net_${toString index}";
  freeNet = index: if builtins.hasAttr (netName index) topPorts || builtins.hasAttr (netName index) instances
    then freeNet (index + 1) else index;
  allocated = lib.foldl' (acc: ref: let index = freeNet acc.next; in {
    next = index + 1; nets = acc.nets // { ${key ref} = { name = netName index; inherit (ep ref) width; }; };
  }) { next = 0; nets = {}; } internal;
  outputNet = ref: let pin = findPin ref; in if pin != null then pin else allocated.nets.${key ref}.name;
  dataNet = ref: if (ep ref).direction == "output" then outputNet ref else
    let pin = findPin ref; in if pin != null then pin else outputNet (findDriver ref).from;
  bindings = mapAttrs (name: i: let c = machine.components.${i.component}; in
    (builtins.listToAttrs (concatMap (local: let
      clock = c.clocks.${local}; domain = i.clocks.${local}; reset = domains.${domain}.reset;
    in [ { name = clock.port; value = clockPins.${domain}.port; } ] ++ lib.optional (reset != null)
      { name = clock.reset.port; value = resetPins.${reset.signal}.port; }) (attrNames c.clocks)))
    // mapAttrs (port: _: dataNet (endpoint name port)) i.ports
  ) instances;
  # References remain ordered per component; global closure respects every
  # source-order dependency and deduplicates shared files deterministically.
  views = mapAttrs (name: i: i.selectedView // { component = i.component; identity = i.identity; }) instances;
  refsFor = v: map (path: { inherit path; inherit (v) format; }) v.sources;
  # Multiple instances may specialize one module, but a module name must
  # not select competing implementations or declared HDL signatures.
  moduleDefinitions = lib.groupBy (v: v.top) (attrValues views);
  moduleDefinition = v: {
    inherit (v) format sources identity;
    inherit (machine.components.${v.component}) ports clocks;
  };
  compatibleModules = lib.all (vs: lib.all (v: moduleDefinition v == moduleDefinition (builtins.head vs)) vs) (attrValues moduleDefinitions);
  sequences = map refsFor (attrValues views);
  allRefs = unique (lib.concatLists sequences);
  before = ref: seq: if seq == [] || builtins.head seq == ref then [] else [ (builtins.head seq) ] ++ before ref (builtins.tail seq);
  predecessors = ref: unique (concatMap (seq: if builtins.elem ref seq then before ref seq else []) sequences);
  orderRefs = done: remaining: if remaining == [] then done else let
    ready = lib.findFirst (r: lib.all (p: builtins.elem p done) (predecessors r)) null remaining;
  in if ready == null then throw "FPGA generation: conflicting source ordering" else
    orderRefs (done ++ [ ready ]) (builtins.filter (r: r != ready) remaining);
  references = orderRefs [] allRefs;
  rtlFormats = [ "verilog" "systemverilog" ];
  netlistFormats = [ "yosys-json" "vivado-dcp" ];
  # Escaped identifiers cover legal HDL names that happen to be keywords.
  hdl = name: "\\${name} ";
  width = n: lib.optionalString (n > 1) "[${toString (n - 1)}:0] ";
  # JSON string quoting agrees with Verilog for printable ASCII, including
  # quotes and backslashes. Other literals require an explicit adapter.
  parameter = v: if builtins.isBool v then (if v then "1'b1" else "1'b0") else if builtins.isInt v then toString v
    else if builtins.match "[ -~]*" v != null then builtins.toJSON v
    else throw "FPGA generation: unsupported non-printable or non-ASCII parameter string";
  join = lib.concatStringsSep;
  renderInstance = name: v: let
    parameters = mapAttrsToList (n: value: ".${hdl n}(${parameter value})") v.parameters;
    ports = mapAttrsToList (n: net: ".${hdl n}(${hdl net})") bindings.${name};
  in "  ${hdl v.top}${lib.optionalString (parameters != []) "#(${join ", " parameters}) "}${hdl name}(${join ", " ports});\n";
  rtl = "module ${hdl top}(\n" + join ",\n" (map (name: let p = topPorts.${name}; in
    "  ${p.direction} wire ${width p.width}${hdl name}") portOrder) + "\n);\n"
    + lib.concatMapStrings (ref: let n = allocated.nets.${key ref}; in "  wire ${width n.width}${hdl n.name};\n") internal
    + lib.concatStrings (mapAttrsToList renderInstance views) + "endmodule\n";
  pin = port: pad: { inherit port pad; inherit (platform.pins.${pad}) packagePin ioStandard; };
  pins = map (b: pin b.port b.pad) (attrValues clockPins ++ attrValues resetPins)
    ++ concatMap (name: let b = pinBindings.${name}; in lib.imap0 (index: pad:
      pin (name + lib.optionalString (builtins.length b.pads > 1) "[${toString index}]") pad) b.pads) (attrNames pinBindings);
  clocks = mapAttrs (name: d: { inherit (d) rateHz edge reset; port = clockPins.${name}.port; }) domains;
  # Braced vector selectors protect brackets from Tcl substitution.
  selector = name: if lib.hasInfix "[" name then "{${name}}" else name;
  safeToken = value: builtins.match "[A-Za-z0-9_]+" value != null;
  xdc = lib.concatMapStrings (p: "set_property PACKAGE_PIN ${p.packagePin} [get_ports ${selector p.port}]\nset_property IOSTANDARD ${p.ioStandard} [get_ports ${selector p.port}]\n") pins
    + lib.concatStrings (mapAttrsToList (name: c: "create_clock -period ${builtins.toJSON (1000000000.0 / c.rateHz)} -name ${name} [get_ports ${c.port}]\n") clocks);
  manifest = {
    version = 1;
    status = "logical-unbound";
    inherit top bindings topPorts portOrder views references pins clocks resetPins;
    nets = map (ref: allocated.nets.${key ref} // { source = ref; }) internal;
    inherit instances;
    inherit (machine) backend links pinBindings qualification;
    inherit (platform) part;
    sources = builtins.filter (r: builtins.elem r.format rtlFormats) references;
    netlists = builtins.filter (r: builtins.elem r.format netlistFormats) references;
    placementIntent = { machine = machine.placement; components = mapAttrs (_: i: { inherit (i) placement placementRoles; }) instances; };
  };
  files = { "integration.v" = rtl; "constraints.xdc" = xdc; "integration.json" = builtins.toJSON manifest + "\n"; };
in
assert require (plan.version == 2 && builtins.intersectAttrs machine plan == machine) "expected a consistent evaluated version-2 machine plan";
assert require (builtins.match "[A-Za-z_][A-Za-z0-9_]*" top != null) "invalid top name";
assert require (lib.all (n: !(builtins.hasAttr n topPorts)) (attrNames instances)) "instance collides with top-level port";
assert require (!(builtins.elem top (map (v: v.top) (attrValues views)))) "top collides with component module";
assert require compatibleModules "conflicting definitions for a selected module name";
assert require (lib.all (v: builtins.elem v.format (rtlFormats ++ netlistFormats ++ lib.optional componentElaboration "pipelinec")) (attrValues views)) "view needs an explicit elaboration adapter";
assert require (builtins.length (unique (map (r: r.path) allRefs)) == builtins.length allRefs) "one source has incompatible formats";
assert require (lib.all (p: safeToken p.packagePin && safeToken p.ioStandard) pins) "unsafe XDC pin property";
builtins.deepSeq files { inherit manifest files; }
