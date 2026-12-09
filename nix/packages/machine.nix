# Conventional whole-device implementation. Component synthesis is not a
# predecessor of a monolithic control, and siblings are not synthesis inputs.
{ pkgs, packages, toolchain, system, plan, name, mode ? "linked", seed ? 1 }:
let
  inherit (pkgs) lib;
  inherit (import ../lib { inherit lib; }) generateMachine;
  generated = generateMachine { inherit plan; top = "machine_top"; componentElaboration = mode == "linked"; };
  artifact = file: pkgs.writeText file generated.files.${file};
  component = i: import ./component.nix {
    inherit pkgs packages;
    component = plan.components.${i.component}; viewName = i.view;
    backend = plan.backend; part = plan.platform.part; parameters = i.parameters;
  };
  components = builtins.mapAttrs (_: component) plan.instances;
  part = plan.platform.part;
  source = (import ../lib/sources.nix { inherit lib; }).select {
    root = ../..; files = map (r: r.path) generated.manifest.sources;
    name = "machine-${name}-rtl";
  };
  request = pkgs.writeText "machine-${name}-${mode}-request.json" (builtins.toJSON {
    inherit mode;
    components = if mode == "linked" then builtins.mapAttrs (_: d: [ d.request d ]) components else {};
    sources = if mode == "monolithic-control" then map (r: "${source}/${r.path}") generated.manifest.sources else [];
  });
  bridge = lib.fileset.toSource { root = ./.; fileset = lib.fileset.unions [ ./link-machine.py ./component-netlist.py ./implementation-bundle.py ]; };
  xray = "${packages.nextpnr-patched}/share/nextpnr/external/prjxray-db";
  packagePins = "${xray}/artix7/${part}/package_pins.csv";
  open = toolchain.devShells.${system}.default;
  recipe = pkgs.writeText "machine-${name}-recipe.json" (builtins.toJSON {
    id = "fixture/${name}"; backend = "fpgatool-openxc7";
    implementation = { synthesis = "explicit-registers"; bitstream = name; timing_model = "pinned-default"; route = { inherit seed; }; };
    machine = { inherit mode; integration = generated.manifest; };
    acceptance = { max_hold_violations = 0; require_device_id = true; clocks = builtins.listToAttrs (map (c: { name = c.port; value = c.rateHz / 1000000.0; }) (builtins.attrValues generated.manifest.clocks)); };
  });
  receipt = pkgs.writeText "machine-${name}-${mode}-map-inputs.json" (builtins.toJSON {
    schema = 1; stage = "map"; backend = "openxc7"; device = part;
    system = pkgs.stdenv.hostPlatform.system;
    options = { transforms = []; padding_names = []; padding_marked_names = []; padding_count = null; buffer_parity = false; };
    tools = { inherit bridge request packagePins; inherit (pkgs) yosys python312; };
  });
  mapped = pkgs.runCommand "fpga-machine-${name}-${mode}-map" {
    nativeBuildInputs = [ pkgs.python312 pkgs.yosys ];
    passthru = { inherit components request generated; };
  } ''
    python3 -B ${bridge}/link-machine.py ${request} ${artifact "integration.json"} ${artifact "constraints.xdc"} ${artifact "integration.v"} ${packagePins} ${receipt} "$out" ${pkgs.yosys}/share/yosys/xilinx/cells_sim.v || { cat map.log 2>/dev/null || true; exit 1; }
  '';
  routed = import ./route.nix {
    inherit pkgs mapped part seed xray;
    router = packages.nextpnr-compat; python = pkgs.python312;
    timingDatabase = import ./timing-database.nix { inherit pkgs; nextpnr = packages.nextpnr-patched; defaultChipdb = packages.basys3-chipdb; model = "pinned-default"; };
    chipdbName = "xc7a35tcpg236.bin";
    pinAudit = false;
  };
  accepted = import ./accept.nix { inherit pkgs mapped routed; recipeFile = recipe; };
  packed = import ./pack.nix { inherit pkgs mapped routed accepted part xray name; recipeFile = recipe; inherit (open) prjxray; python = pkgs.python312; pythonPath = open.openxc7PythonPath; };
in assert builtins.elem mode [ "linked" "monolithic-control" ];
   assert plan.backend == "openxc7" && part == "xc7a35tcpg236-1";
   assert builtins.length (builtins.attrNames plan.domains) == 1;
   packed // { inherit mapped routed accepted components recipe mode; }
