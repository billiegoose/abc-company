{ pkgs, packages }:
let
  inherit (pkgs) lib;
  video = import ../machines/video.nix { inherit lib; };
  build = component: let
    view = component.views.pypeline;
    source = (import ../lib/sources.nix { inherit lib; }).select {
      root = ../..; files = view.sources; name = "${component.identity.name}-source";
    };
    isMouse = view.top == "mouse_video";
    contract = {
      schema = 1; backend = "openxc7"; part = "xc7a35tcpg236-1";
      inherit (component) identity clocks ports latency;
      inherit (view) top sources;
      sourceHashes = map (path: { inherit path; sha256 = builtins.hashFile "sha256" (../.. + "/${path}"); }) view.sources;
      compiler = toString packages.pipelinec-simulation;
      yosys = toString pkgs.yosys;
      ghdl = toString pkgs.ghdl;
      ghdlPlugin = toString pkgs.yosys-ghdl;
    } // lib.optionalAttrs isMouse {
      pixelEnableTransformSha256 = builtins.hashFile "sha256" ./video-pixel-enable.py;
    };
    request = pkgs.writeText "${component.identity.name}-request.json" (builtins.toJSON contract);
  in pkgs.runCommand "fpga-${component.identity.name}-openxc7" {
    nativeBuildInputs = [ packages.pipelinec-simulation-environment pkgs.yosys pkgs.ghdl pkgs.yosys-ghdl ];
    passthru = { inherit contract request source; };
  } ''
    export HOME="$TMPDIR"
    export PYPELINEC_CACHE_DIR="$TMPDIR/cache"
    export GHDL_PREFIX=${pkgs.ghdl}/lib/ghdl
    export PYPELINE_SIM_SOFT_OPS=none
    pipelinec-python ${if isMouse then ./video-mouse-component.py else ./video-component.py} ${request} ${source} "$out"${lib.optionalString isMouse " ${./video-pixel-enable.py}"} || { cat synthesis.log 2>/dev/null || true; exit 1; }
  '';
  bars = build video.plans.bars.components.generator;
  black = build video.plans.black.components.generator;
  mouse = build video.plans.bars.components.mouse;
  mouseBlack = build video.plans.black.components.mouse;
in assert mouse.drvPath == mouseBlack.drvPath; assert bars.drvPath != black.drvPath; {
  component--video-bars = bars;
  component--video-black = black;
  component--mouse-video = mouse;
}
