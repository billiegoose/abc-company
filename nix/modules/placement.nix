# Logical placement intent only; no claim that a backend implements it.
{ lib, member }:
let
  t = import ./hardware-types.nix { inherit lib; };
  inherit (t) types required defaulted fields list name positive text;
  point = fields { x = types.int; y = types.int; };
  coordinate = fields { coordinateSystem = name; maxWidth = positive; maxHeight = positive; };
  group = t.record {
    kind = required (types.enum [ "proximity" "relative" "region" "fixed" ]);
    members = required (list member);
    enforcement = required (types.enum [ "required" "preferred" ]);
    footprint = defaulted (types.nullOr coordinate) null;
    coordinateSystem = defaulted (types.nullOr name) null;
    offsets = defaulted (list point) [];
    region = defaulted (types.nullOr (fields { minX = types.ints.unsigned; minY = types.ints.unsigned; maxX = types.ints.unsigned; maxY = types.ints.unsigned; })) null;
    sites = defaulted (list text) [];
  };
in t.record { groups = defaulted (t.uniqueAttrs group) {}; }
