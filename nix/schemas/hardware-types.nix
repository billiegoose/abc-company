{ lib }:
let
  inherit (lib) types mkOption;
  required = type: mkOption { inherit type; };
  defaulted = type: default: mkOption { inherit type default; };
  record = options: types.submodule { inherit options; };
  fields = attrs: record (lib.mapAttrs (_: required) attrs);
  text = types.nonEmptyStr;
  name = types.strMatching "[A-Za-z_][A-Za-z0-9_-]*";
  positive = types.ints.positive;
  list = type: types.uniq (types.listOf type);
  uniqueAttrs = type: types.attrsOf (types.uniq type);
  backend = types.enum [ "openxc7" "vivado" ];
  direction = types.enum [ "input" "output" ];
  edge = types.enum [ "rising" "falling" ];
  reset = fields {
    kind = types.enum [ "none" "synchronous" "asynchronous" ];
    port = types.nullOr hdlName;
    active = types.nullOr (types.enum [ "high" "low" ]);
    release = types.nullOr (types.enum [ "synchronous" "asynchronous" ]);
  };
  clock = fields { rateHz = positive; port = hdlName; inherit edge reset; };
  initialization = fields {
    kind = types.enum [ "power-up" "reset" "unspecified" ];
    # Exact unsigned bit vector, not a host-sized integer.
    bits = types.nullOr (types.strMatching "[01]+");
  };
  hdlName = types.strMatching "[A-Za-z_][A-Za-z0-9_]*";
  registerName = hdlName;
  register = fields { name = registerName; width = positive; clock = name; inherit initialization; };
  endpoint = fields { instance = name; port = name; };
  parameter = types.oneOf [ types.bool types.int types.str ];
  port = fields {
    inherit direction initialization;
    width = positive;
    clock = types.nullOr name;
    register = types.nullOr registerName;
    # Only registered-sample-v1 and registered-vector-v1 are directly wired.
    # All other semantics terminate at explicit integration components.
    protocol = text;
  };
  view = record {
    top = required hdlName;
    format = required (types.enum [ "verilog" "systemverilog" "vhdl" "pipelinec" "yosys-json" "vivado-dcp" ]);
    sources = required (list text);
    backends = required (list backend);
    parameters = defaulted (types.attrsOf parameter) {};
  };
  component = record {
    identity = required (fields { vendor = text; library = text; name = text; version = text; });
    kind = defaulted (types.enum [ "logic" "integration" ]) "logic";
    integration = defaulted (list (types.enum [ "cdc" "reset" "protocol" "fanout" "external" ])) [];
    clockInteraction = defaulted (types.nullOr (types.enum [ "independent" "integration" ])) null;
    views = required (uniqueAttrs view);
    clocks = required (uniqueAttrs clock);
    ports = required (uniqueAttrs port);
    registers = required (list register);
    placementRoles = defaulted (uniqueAttrs (types.enum [ "logic" "bram" "dsp" "io" "clock" ])) {};
    placement = defaulted (import ./placement.nix { inherit lib; member = name; }) {};
    # Evidence requirements, not qualification results.
    qualification = defaulted (types.listOf text) [];
    # Optional explicit per-output latency for integration protocols. A
    # variable latency has a bounded mechanism described by qualification.
    latency = defaulted (types.attrsOf (fields {
      kind = types.enum [ "combinational" "registered" "conditional" ];
      cycles = types.ints.unsigned;
    })) {};
  };
in {
  inherit types required defaulted record fields text name hdlName positive list uniqueAttrs backend direction edge reset clock initialization endpoint parameter port view component;
}
