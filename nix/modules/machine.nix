{ lib, ... }:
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

in {
  imports = [ ./component.nix ];
  options = {
    platform = required (types.uniq (t.record { part = required text; pins = required (uniqueAttrs pin); coordinateSystems = defaulted (uniqueAttrs coordinateSystem) {}; oscillators = defaulted (uniqueAttrs oscillator) {}; }));
    backend = required (types.uniq t.backend);
    domains = required (uniqueAttrs domain);
    instances = required (uniqueAttrs instance);
    links = defaulted (uniqueAttrs (fields { from = t.endpoint; to = t.endpoint; })) {};
    # Clock/reset pins belong to the machine; regular pins map whole vectors
    # in least-significant-bit-first order. No implicit splitting or fanout.
    clockPins = defaulted (uniqueAttrs (fields { pad = name; port = t.hdlName; })) {};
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
