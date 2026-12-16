{
  description = "ANANA FPGA build infrastructure";

  inputs = {
    toolchain.url = "path:./toolchains/fpgatool/toolchain";
    pipelinec = {
      url = "github:billiegoose/PipelineC/b5a81c92f22ae613ffb1bfcad30db7410922f2c7";
      flake = false;
    };
    nixpkgs.follows = "toolchain/nixpkgs";
  };

  outputs = { self, toolchain, nixpkgs, pipelinec }:
    import ./nix { inherit toolchain nixpkgs pipelinec; };
}
