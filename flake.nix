{
  description = "ANANA FPGA build infrastructure";

  inputs = {
    toolchain.url = "path:./tools/fpgatool/toolchain";
    nixpkgs.follows = "toolchain/nixpkgs";
  };

  outputs = { self, toolchain, nixpkgs }:
    import ./nix { inherit toolchain nixpkgs; };
}
