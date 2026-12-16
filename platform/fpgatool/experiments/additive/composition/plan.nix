{ nixpkgs ? import ./nixpkgs.nix }:
let
  lib = import (nixpkgs + "/lib");
  fixture = import ./fixture.nix;
  resolve = import ./resolve.nix;
in
builtins.mapAttrs (_: module: resolve { inherit lib; modules = [ module ]; }) fixture
