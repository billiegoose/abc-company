{ lib, config, ... }:
let
  t = import ./hardware-types.nix { inherit lib; };
  inherit (t) types required defaulted fields uniqueAttrs name text positive list;
  instance = t.record {
    component = required name;
    view = required name;
    clocks = required (types.attrsOf name);
    parameters = defaulted (types.attrsOf t.parameter) {};
  };
  # A reset domain is a physical signal identity, not just a polarity.
  domain = fields {
    rateHz = positive;
    edge = t.edge;
    reset = types.nullOr (fields {
      signal = name;
      kind = types.enum [ "synchronous" "asynchronous" ];
      active = types.enum [ "high" "low" ];
      release = types.enum [ "synchronous" "asynchronous" ];
    });
  };
  coordinateSystem = fields { resourceClasses = list (types.enum [ "logic" "bram" "dsp" "io" "clock" ]); };
  pin = t.record {
    packagePin = required text;
    ioStandard = required text;
    direction = defaulted (types.nullOr (types.enum [ "input" "output" "inout" ])) null;
  };
  oscillator = fields { pad = name; rateHz = positive; edge = t.edge; };
  boards = import ../boards.nix { inherit lib; };
  defaults = (import ../lib/boards.nix { inherit lib; }).machineBoard boards.${config.board};

in {
  imports = [ ./component.nix ];
  options = {
    board = lib.mkOption {
      type = types.nullOr (types.enum (builtins.attrNames boards));
      default = null;
      description = "Registered physical board. Its validated pins, part and oscillators are authoritative.";
    };
    platform = lib.mkOption {
      type = types.nullOr (types.uniq (t.record { part = required text; pins = required (uniqueAttrs pin); coordinateSystems = defaulted (uniqueAttrs coordinateSystem) {}; oscillators = defaulted (uniqueAttrs oscillator) {}; }));
      default = null;
      description = "Explicit platform for synthetic or custom machines without a registered board; mutually exclusive with board.";
    };
    backend = required (types.uniq t.backend);
    domains = lib.mkOption {
      type = uniqueAttrs domain;
      default = if config.board == null then throw "FPGA machine: explicit platform requires clock domains" else defaults.domains;
      description = "Logical clock domains; defaults to the selected board's physical oscillators.";
    };
    instances = required (uniqueAttrs instance);
    links = defaulted (uniqueAttrs (fields { from = t.endpoint; to = t.endpoint; })) {};
    # Clock/reset pins belong to the machine; regular pins map whole vectors
    # in least-significant-bit-first order. No implicit splitting or fanout.
    clockPins = lib.mkOption {
      type = uniqueAttrs (fields { pad = name; port = t.hdlName; });
      default = if config.board == null then {} else defaults.clockPins;
      description = "Machine clock pad and HDL port bindings; defaults to the selected board's oscillator bindings.";
    };
    resetPins = defaulted (uniqueAttrs (fields {
      pad = name; port = t.hdlName;
      kind = types.enum [ "synchronous" "asynchronous" ];
      active = types.enum [ "high" "low" ];
      release = types.enum [ "synchronous" "asynchronous" ];
    })) {};
    pinBindings = defaulted (uniqueAttrs (fields { endpoint = t.endpoint; pads = list name; mode = types.enum [ "external" "observation" ]; })) {};
    placement = defaulted (import ./placement.nix { inherit lib; member = fields { instance = name; role = name; }; }) {};
    qualification = defaulted (types.listOf text) [];
  };
}
