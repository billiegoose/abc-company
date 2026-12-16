{ lib, modules }:
let
  inherit (lib) all concatLists genAttrs mapAttrs unique;
  cfg = (lib.evalModules { modules = [ ./options.nix ] ++ modules; }).config;
  inherit (cfg) components links order platform;
  definitions = lib.groupBy (component: builtins.toJSON component.identity) (builtins.attrValues components);
  compatibleDefinition = instances:
    let definition = component: builtins.removeAttrs component [ "instance" ];
    in all (component: definition component == definition (builtins.head instances)) instances;
  layerId = lib.toUpper;
  prefixOf = index: lib.concatMapStrings layerId (lib.take (index + 1) order);
  ordinal = builtins.listToAttrs (lib.imap0 (index: name: { inherit name; value = index; }) order);

  endpointName = endpoint: "${endpoint.layer}.${endpoint.port}";
  endpoint = name: ref:
    if builtins.hasAttr ref.layer components && builtins.hasAttr ref.port components.${ref.layer}.ports
    then components.${ref.layer}.ports.${ref.port}
    else throw "link ${name}: unknown endpoint ${endpointName ref}";

  connected = mapAttrs (name: link:
    let
      from = endpoint name link.from;
      to = endpoint name link.to;
      abi = port: { inherit (port) protocol width clock; };
    in
    if from.direction != "output" || to.direction != "input" then
      throw "link ${name}: expected an output connected to an input"
    else if abi from != abi to then
      throw "link ${name}: incompatible protocol, width or clock domain"
    else if ordinal.${link.from.layer} >= ordinal.${link.to.layer} then
      throw "link ${name}: producer must precede consumer"
    else {
      owner = layerId link.from.layer;
      consumer = layerId link.to.layer;
      driver = "${components.${link.from.layer}.instance}.${from.register}";
      sink_register = "${components.${link.to.layer}.instance}.${to.register}";
      reserve_at_prefix = prefixOf ordinal.${link.from.layer};
      inherit (from) width clock;
    }) links;

  componentInputs = concatLists (lib.mapAttrsToList (layer: component:
    lib.mapAttrsToList (port: _: endpointName { inherit layer port; })
      (lib.filterAttrs (_: binding: binding.direction == "input") component.ports)
  ) components);
  drivers = map (link: endpointName link.from) (builtins.attrValues links);
  sinks = map (link: endpointName link.to) (builtins.attrValues links);
  launchRegisters = map (link: link.driver) (builtins.attrValues connected);
  captureRegisters = map (link: link.sink_register) (builtins.attrValues connected);
  clockOwner = builtins.head order;

  resolvedPins = mapAttrs (layer: bindings:
    if !(builtins.hasAttr layer components) then throw "pin bindings for unknown layer ${layer}"
    else mapAttrs (name: binding:
      let
        component = components.${layer};
        clockPin = layer == clockOwner && name == "clk";
        validPort = if clockPin then
          binding.port == (component.clocks.sys_clk.port or null) && binding.pad == platform.clockPad
        else (component.ports.${binding.port}.direction or null) == "output";
      in
      if !validPort then throw "pin ${layer}.${name}: incompatible fixture port or clock pad"
      else platform.pins.${binding.pad} or (throw "pin ${layer}.${name}: unknown board pin ${binding.pad}")
    ) bindings
  ) cfg.pinBindings;
  pinPorts = concatLists (map builtins.attrNames (builtins.attrValues resolvedPins));
  packagePins = concatLists (map builtins.attrValues (builtins.attrValues resolvedPins));

  validComponent = name: component:
    let
      supportedClocks = lib.mapAttrsToList (clock: requirement:
        if (platform.clockRatesHz.${clock} or null) == requirement.rateHz then true
        else throw "component ${name}: incompatible clock ${clock} (${toString requirement.rateHz} Hz)"
      ) component.clocks;
      boundPorts = lib.mapAttrsToList (port: value:
        if builtins.hasAttr value.clock component.clocks && builtins.elem value.register component.registers
        then true
        else throw "component ${name} port ${port}: undeclared clock or register"
      ) component.ports;
    in all (x: x) (supportedClocks ++ boundPorts);

  emptyFields = names: genAttrs names (_: null);
  ownership = {
    version = 1;
    inherit (platform) part;
    status = "unbound";
    prefix = null;
    prefix_order = lib.imap0 (index: _: prefixOf index) order;
    layers = builtins.listToAttrs (map (name: {
      name = layerId name;
      value = {
        inherit (components.${name}) instance registers;
        constraint_file = components.${name}.view.constraintFile;
        pins = resolvedPins.${name} or {};
      };
    }) order);
    interfaces = connected;
    sampling = {
      edge = "rising";
      initial_register_value = 0;
      reset = "none";
      flow_control = "none";
      launch_to_capture_cycles = 1;
      capture_to_launch_cycles = 1;
      protocol = "one sample every cycle";
    };
    clocks.sys_clk = {
      owner = layerId clockOwner;
      port = "clk";
      period_ns = 1000000000.0 / platform.clockRatesHz.sys_clk;
      reserve_at_prefix = prefixOf 0;
      consumers = map layerId (builtins.filter (name: components.${name}.clocks ? sys_clk) order);
    };
    provenance = emptyFields [
      "backend" "tool_versions_and_build_ids" "device_database_identity"
      "source_revision_and_input_hashes" "logical_contract_sha256" "effective_constraints_sha256"
      "command_and_seed" "parent_manifest_sha256" "parent_implementation_artifact_sha256"
      "implementation_artifact_sha256"
    ];
    bindings = emptyFields [
      "cells" "bels" "sites" "routing" "configuration" "clock_routes"
      "attachment_points" "effective_constraints"
    ];
  };
  sort = lib.sort builtins.lessThan;
in
if order == [] || sort order != builtins.attrNames components || unique (map layerId order) != map layerId order then
  throw "layer order must list each component once with a distinct layer ID"
else if lib.length (unique (map (component: component.instance) (builtins.attrValues components))) != lib.length order then
  throw "duplicate hardware instance"
else if !all compatibleDefinition (builtins.attrValues definitions) then
  throw "a component identity resolves to conflicting definitions"
else if !all (x: x) (lib.mapAttrsToList validComponent components) then
  throw "invalid component"
else builtins.deepSeq connected (
  if sort sinks != sort componentInputs then
    throw "each input endpoint needs exactly one driver"
  else if lib.length captureRegisters != lib.length (unique captureRegisters) then
    throw "each capture register needs exactly one driver"
  else if lib.length drivers != lib.length (unique drivers)
       || lib.length launchRegisters != lib.length (unique launchRegisters) then
    throw "registered-sample-v1 supports one downstream receiver per launch register"
  else if lib.length (unique pinPorts) != lib.length pinPorts
       || lib.length (unique packagePins) != lib.length packagePins then
    throw "conflicting board pin ownership"
  else if ((resolvedPins.${clockOwner} or {}).clk or null) == null then
    throw "first layer must own the fixture clock pad"
  else {
    version = 1;
    inherit components links order ownership platform;
    inherit (cfg) pinBindings;
    qualification = sort (unique cfg.qualification);
  }
)
