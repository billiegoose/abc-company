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
in { inherit types required defaulted record fields text name positive list uniqueAttrs; }
