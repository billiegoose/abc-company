{ lib, plan, order }:
let
  layerId = lib.toUpper;
  prefixOf = index: lib.concatMapStrings layerId (lib.take (index + 1) order);
  ordinal = builtins.listToAttrs (lib.imap0 (index: name: { inherit name; value = index; }) order);
  clockOwner = builtins.head order;
  instanceFor = name: plan.instances."u_${name}";
  layerFor = ref: (plan.instances.${ref.instance}).component;
  pad = name: plan.platform.pins.${name}.packagePin;
  clockPin = plan.clockPins.sys_clk;
  emptyFields = names: lib.genAttrs names (_: null);
in {
  version = 1;
  inherit (plan.platform) part;
  status = "unbound";
  prefix = null;
  prefix_order = lib.imap0 (index: _: prefixOf index) order;
  layers = builtins.listToAttrs (map (name: {
    name = layerId name;
    value = {
      instance = "u_${name}";
      registers = map (r: r.name + lib.optionalString (r.width > 1) "[${toString (r.width - 1)}:0]") (instanceFor name).registers;
      constraint_file = "${name}.xdc";
      pins = lib.mapAttrs (_: binding: pad (builtins.head binding.pads))
        (lib.filterAttrs (_: binding: binding.endpoint.instance == "u_${name}") plan.pinBindings)
        // lib.optionalAttrs (name == clockOwner) { ${clockPin.port} = pad clockPin.pad; };
    };
  }) order);
  interfaces = lib.mapAttrs (_: link:
    let from = layerFor link.from; to = layerFor link.to;
        source = (instanceFor from).ports.${link.from.port};
        sink = (instanceFor to).ports.${link.to.port};
    in assert ordinal.${from} < ordinal.${to};
    {
      owner = layerId from;
      consumer = layerId to;
      driver = "${link.from.instance}.${source.register}";
      sink_register = "${link.to.instance}.${sink.register}";
      reserve_at_prefix = prefixOf ordinal.${from};
      inherit (source) width;
      clock = (instanceFor from).clocks.${source.clock};
    }) plan.links;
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
    port = clockPin.port;
    period_ns = 1000000000.0 / plan.domains.sys_clk.rateHz;
    reserve_at_prefix = prefixOf 0;
    consumers = map layerId (builtins.filter (name: (instanceFor name).clocks ? sys_clk) order);
  };
  provenance = emptyFields [
    "backend" "tool_versions_and_build_ids" "device_database_identity"
    "source_revision_and_input_hashes" "logical_contract_sha256" "effective_constraints_sha256"
    "command_and_seed" "parent_manifest_sha256" "parent_implementation_artifact_sha256"
    "implementation_artifact_sha256"
  ];
  bindings = emptyFields [ "cells" "bels" "sites" "routing" "configuration" "clock_routes" "attachment_points" "effective_constraints" ];
}
