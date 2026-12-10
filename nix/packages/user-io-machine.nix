# The standalone board target consumes the exact OOC user-IO subsystem also
# linked into the composed kitchen sink. No synthesis of its logic here.
{ pkgs, packages, toolchain, system, components, recipe }:
let
  inherit (pkgs) lib;
  logical = (import ../machines/user-io.nix { inherit lib; }).plan;
  user = components.component--user-io;
  integration = user.generated.manifest;
  plan = {
    schema = 1; profile = "user-io-platform-v1"; backend = "openxc7";
    inherit (recipe) id;
    inherit (logical.platform) part;
    platform = logical.platform;
    instances.userIo = integration;
    pins = map (p: p // { inherit (logical.platform.pins.${p.pad}) direction; }) integration.pins;
    clocks.clk = 100.0;
    strategy = "linked"; physicalPreservation = false;
  };
  planFile = pkgs.writeText "led-chaser-integration.json" (builtins.toJSON plan);
  bridge = lib.fileset.toSource { root = ./.; fileset = lib.fileset.unions [ ./kitchen-sink.py ./link-machine.py ./component-netlist.py ./implementation-bundle.py ]; };
  xray = "${packages.nextpnr-patched}/share/nextpnr/external/prjxray-db";
  packagePins = "${xray}/artix7/${plan.part}/package_pins.csv";
  receipt = pkgs.writeText "led-chaser-map-inputs.json" (builtins.toJSON {
    schema = 1; stage = "map"; backend = "openxc7"; device = plan.part;
    system = pkgs.stdenv.hostPlatform.system;
    options = { transforms = []; padding_names = []; padding_marked_names = []; padding_count = null; buffer_parity = false; };
    tools = { inherit bridge packagePins; inherit (pkgs) yosys python312; };
  });
  mapped = pkgs.runCommand "fpga-led-chaser-map" {
    nativeBuildInputs = [ pkgs.yosys pkgs.python312 ];
    passthru = { inherit user planFile plan; };
  } ''
    python3 -B ${bridge}/kitchen-sink.py user-io ${planFile} ${user} ${receipt} ${packagePins} ${pkgs.yosys}/share/yosys/xilinx/cells_sim.v "$out" || { cat map.log 2>/dev/null || true; exit 1; }
  '';
  part = plan.part;
  routed = import ./route.nix {
    inherit pkgs mapped part xray; seed = recipe.implementation.route.seed;
    router = packages.nextpnr-compat; python = pkgs.python312;
    timingDatabase = import ./timing-database.nix { inherit pkgs; nextpnr = packages.nextpnr-patched; defaultChipdb = packages.basys3-chipdb; model = "pinned-default"; };
    chipdbName = "xc7a35tcpg236.bin";
  };
  recipeFile = pkgs.writeText "led-chaser-machine-recipe.json" (builtins.toJSON {
    inherit (recipe) id backend acceptance implementation;
    machine = { mode = "linked"; integration = plan; };
  });
  accepted = import ./accept.nix { inherit pkgs mapped routed recipeFile; };
  open = toolchain.devShells.${system}.default;
  packed = import ./pack.nix { inherit pkgs mapped routed accepted part xray recipeFile; name = "led-chaser"; inherit (open) prjxray; python = pkgs.python312; pythonPath = open.openxc7PythonPath; };
in {
  machine--user-io--mapped = mapped;
  machine--user-io--routed = routed;
  machine--user-io--accepted = accepted;
  machine--user-io = packed;
  fpgatool--led-chaser--map = mapped;
  fpgatool--led-chaser--route = routed;
  fpgatool--led-chaser--accept = accepted;
  fpgatool--led-chaser--bitstream = packed;
  fpgatool--led-chaser = packed;
}
