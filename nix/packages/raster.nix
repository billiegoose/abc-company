{ pkgs, packages, toolchain, system, recipe }:
let
  source = (import ../lib/sources.nix { inherit (pkgs) lib; }).boardDesign ../.. recipe;
  entry = "platform/fpgatool/build/${builtins.dirOf recipe.design.prepare.generated_entry}/runtime/${builtins.baseNameOf recipe.design.prepare.generated_entry}";
  prepared = pkgs.runCommand "fpga-raster-runtime-prepare" {
    nativeBuildInputs = [ pkgs.python312 ];
  } ''
    python3 -B ${./prepare-raster.py} ${source} "$out" ${pkgs.lib.escapeShellArg recipe.design.prepare.script} ${pkgs.lib.escapeShellArg entry}
  '';
  inherit (import ./openxc7-target.nix {
    inherit pkgs packages toolchain system recipe entry;
    source = prepared;
    name = "raster-runtime";
  }) elaboration mapped routed accepted packed;
in {
  raster-engine--runtime--prepare = prepared;
  raster-engine--runtime--elaborate = elaboration;
  raster-engine--runtime--map = mapped;
  raster-engine--runtime--route = routed;
  raster-engine--runtime--accept = accepted;
  raster-engine--runtime--bitstream = packed;
  raster-engine--runtime = packed;
}
