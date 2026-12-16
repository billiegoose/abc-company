let
  pin = (builtins.fromJSON (builtins.readFile ../../../toolchain/flake.lock)).nodes.nixpkgs.locked;
in
builtins.fetchTarball { inherit (pin) url; sha256 = pin.narHash; }
