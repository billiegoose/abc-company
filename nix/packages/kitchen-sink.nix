{ pkgs, packages, toolchain, system, components }:
let
  inherit (pkgs) lib;
  plans = (import ../machines/kitchen-sink.nix { inherit lib; }).plans;
  build = variant: let
    plan = plans.${variant};
    name = "kitchen-sink-${variant}";
    part = plan.part;
    planFile = pkgs.writeText "${name}-integration.json" (builtins.toJSON plan);
    user = components.component--user-io;
    uart = components.machine--uart-echo--linked--mapped;
    video = components."machine--video-${variant}--mapped";
    bridge = lib.fileset.toSource { root = ./.; fileset = lib.fileset.unions [ ./kitchen-sink.py ./link-machine.py ./component-netlist.py ./implementation-bundle.py ]; };
    xray = "${packages.nextpnr-patched}/share/nextpnr/external/prjxray-db";
    packagePins = "${xray}/artix7/${part}/package_pins.csv";
    receipt = pkgs.writeText "${name}-map-inputs.json" (builtins.toJSON {
      schema = 1; stage = "map"; backend = "openxc7"; device = part;
      system = pkgs.stdenv.hostPlatform.system;
      options = { transforms = []; padding_names = []; padding_marked_names = []; padding_count = null; buffer_parity = false; };
      tools = { inherit bridge packagePins; inherit (pkgs) yosys python312; };
    });
    mapped = pkgs.runCommand "fpga-${name}-map" {
      nativeBuildInputs = [ pkgs.yosys pkgs.python312 ];
      passthru = { inherit user uart video planFile; };
    } ''
      python3 -B ${bridge}/kitchen-sink.py ${planFile} ${user} ${uart} ${video} ${receipt} ${packagePins} ${pkgs.yosys}/share/yosys/xilinx/cells_sim.v "$out" || { cat map.log 2>/dev/null || true; exit 1; }
    '';
    routed = import ./route.nix {
      inherit pkgs mapped part xray; seed = 1;
      router = packages.nextpnr-compat; python = pkgs.python312;
      timingDatabase = import ./timing-database.nix { inherit pkgs; nextpnr = packages.nextpnr-patched; defaultChipdb = packages.basys3-chipdb; model = "pinned-default"; };
      chipdbName = "xc7a35tcpg236.bin";
    };
    recipe = pkgs.writeText "${name}-recipe.json" (builtins.toJSON {
      inherit (plan) id;
      backend = "fpgatool-openxc7";
      implementation = { synthesis = "explicit-registers"; bitstream = "kitchen_sink_composed_${variant}"; timing_model = "pinned-default"; route.seed = 1; };
      machine = { mode = "linked"; integration = plan; };
      acceptance = { max_hold_violations = 0; require_device_id = true; clocks = { board = 100.0; pixel = 148.5; }; };
    });
    accepted = import ./accept.nix { inherit pkgs mapped routed; recipeFile = recipe; };
    open = toolchain.devShells.${system}.default;
    packed = import ./pack.nix { inherit pkgs mapped routed accepted part xray name; recipeFile = recipe; inherit (open) prjxray; python = pkgs.python312; pythonPath = open.openxc7PythonPath; };
  in { "machine--${name}--mapped" = mapped; "machine--${name}--routed" = routed; "machine--${name}--accepted" = accepted; "machine--${name}" = packed; } // lib.optionalAttrs (variant == "bars") {
    fpgatool--kitchen-sink-composed--map = mapped;
    fpgatool--kitchen-sink-composed--route = routed;
    fpgatool--kitchen-sink-composed--accept = accepted;
    fpgatool--kitchen-sink-composed--bitstream = packed;
    fpgatool--kitchen-sink-demo--map = mapped;
    fpgatool--kitchen-sink-demo--route = routed;
    fpgatool--kitchen-sink-demo--accept = accepted;
    fpgatool--kitchen-sink-demo--bitstream = packed;
    fpgatool--kitchen-sink-demo = packed;
  };
in build "bars" // build "black"
