{ lib, ... }:
let
  inherit (lib) mkOption types;
  text = types.nonEmptyStr;
  record = fields: types.submodule {
    options = lib.mapAttrs (_: type: mkOption { inherit type; }) fields;
  };
  endpoint = record { layer = text; port = text; };
  port = record {
    direction = types.enum [ "input" "output" ];
    protocol = types.enum [ "registered-sample-v1" ];
    width = types.ints.positive;
    clock = text;
    register = text;
  };
  component = record {
    identity = record { vendor = text; library = text; name = text; version = text; };
    instance = text;
    view = record { top = text; sources = types.listOf text; constraintFile = text; };
    registers = types.listOf text;
    clocks = types.attrsOf (record { rateHz = types.ints.positive; port = text; });
    ports = types.attrsOf port;
  };
in
{
  options = {
    platform = mkOption {
      type = types.uniq (record {
        part = text;
        clockRatesHz = types.attrsOf types.ints.positive;
        clockPad = text;
        pins = types.attrsOf text;
      });
    };
    components = mkOption { type = types.attrsOf (types.uniq component); };
    order = mkOption { type = types.uniq (types.listOf text); };
    links = mkOption {
      type = types.attrsOf (types.uniq (record { from = endpoint; to = endpoint; }));
      default = {};
    };
    pinBindings = mkOption {
      type = types.attrsOf (types.attrsOf (types.uniq (record { pad = text; port = text; })));
    };
    qualification = mkOption {
      type = types.listOf text;
      default = [];
    };
  };
}
