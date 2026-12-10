# Editor-only projection of the authoritative option modules. nixd cannot
# descend through an option leaf into its submodule's declared fields.
{ schema }:
let
  locked = (builtins.fromJSON (builtins.readFile ../flake.lock)).nodes.nixpkgs.locked;
  src = builtins.fetchTree { inherit (locked) type url narHash; };
  lib = import (src.outPath + "/lib");
  modules = import ./schemas;
  expand = options: lib.mapAttrs (_: option:
    let children = builtins.removeAttrs (option.type.getSubOptions (option.loc or [])) [ "_module" ];
    in if children == {} then option else expand children
  ) (builtins.removeAttrs options [ "_module" ]);
in expand (lib.evalModules { modules = [ modules.${schema} ]; }).options
