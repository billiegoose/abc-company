{ pkgs, packages, toolchain, system, videoPackages }:
let
  inherit (pkgs) lib;
  plans = (import ../machines/video.nix { inherit lib; }).plans;
  build = name: let
    plan = plans.${name};
    planFile = pkgs.writeText "video-${name}-integration.json" (builtins.toJSON plan);
    generator = videoPackages."component--video-${name}";
    mouse = videoPackages.component--mouse-video;
    receipt = pkgs.writeText "video-${name}-map-inputs.json" (builtins.toJSON {
      schema = 1; stage = "map"; backend = "openxc7"; device = plan.platform.part;
      system = pkgs.stdenv.hostPlatform.system;
      options = { transforms = []; padding_names = []; padding_marked_names = []; padding_count = null; buffer_parity = false; };
      tools = { inherit (pkgs) yosys python312; bridge = ./video-machine.py; };
    });
    mapped = pkgs.runCommand "fpga-video-${name}-platform-map" {
      nativeBuildInputs = [ pkgs.yosys pkgs.python312 ];
      passthru = { inherit generator mouse planFile; };
    } ''
      python3 ${./video-machine.py} ${planFile} ${../../hardware/components/video/platform.v} ${generator} ${mouse} ${receipt} ${pkgs.yosys}/share/yosys/xilinx/cells_sim.v "$out" || { tail -5 map.log 2>/dev/null || true; exit 1; }
    '';
    routed = import ./route.nix {
      inherit pkgs mapped; part = plan.platform.part; seed = 1;
      router = packages.nextpnr-compat; python = pkgs.python312;
      xray = "${packages.nextpnr-patched}/share/nextpnr/external/prjxray-db";
      timingDatabase = import ./timing-database.nix { inherit pkgs; nextpnr = packages.nextpnr-patched; defaultChipdb = packages.basys3-chipdb; model = "pinned-default"; };
      chipdbName = "xc7a35tcpg236.bin";
    };
  in { "machine--video-${name}--mapped" = mapped; "machine--video-${name}--routed" = routed; };
in build "bars" // build "black"
