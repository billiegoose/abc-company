# Independent synthesis: no machine, pin constraints, routing or sibling source inputs.
{ pkgs, packages, component, viewName, backend, part, parameters ? {}, root ? ../.. }:
let
  inherit (pkgs) lib;
  view = component.views.${viewName};
  effective = view.parameters // parameters;
  clock = builtins.head (builtins.attrValues component.clocks);
  isPython = view.format == "pipelinec";
  source = (import ../lib/sources.nix { inherit lib; }).select {
    inherit root; files = view.sources; name = "component-${component.identity.name}-source";
  };
  contract = {
    schema = 1; inherit backend part viewName;
    format = "yosys-json";
    inherit (component) identity clocks ports registers;
    inherit (view) top sources;
    sourceFormat = view.format;
    parameters = effective;
    compiler = { yosys = toString pkgs.yosys; ghdl = if isPython then toString pkgs.ghdl else null;
      pipelinec = if isPython then toString packages.pipelinec-simulation else null;
      ghdlPlugin = if isPython then toString pkgs.yosys-ghdl else null; };
    sourceHashes = map (path: { inherit path; sha256 = builtins.hashFile "sha256" (root + "/${path}"); }) view.sources;
    synthesis = if button then "xc7-ooc-button-stateful-v1" else if uartFamily then "xc7-ooc-uart-stateful-v1" else "xc7-ooc-no-iopad-no-clkbuf-v2";
  };
  request = pkgs.writeText "component-${component.identity.name}-request.json" (builtins.toJSON contract);
  identifier = s: builtins.match "[A-Za-z_][A-Za-z0-9_]*" s != null;
  registers = builtins.listToAttrs (map (r: { name = r.name; value = r; }) component.registers);
  validRegister = r: identifier r.name && r.clock == builtins.head (builtins.attrNames component.clocks) && r.width > 0 && r.initialization.kind == "power-up" && builtins.match "[01]+" r.initialization.bits != null && builtins.stringLength r.initialization.bits == r.width;
  uartFamily = component.identity.vendor == "anana" && component.identity.library == "uart" && builtins.elem component.identity.name [ "uart-115200" "echo-policy" ] && component.identity.version == "1";
  uartDefinition = (import ../../hardware/components/uart/components.nix).${if uart then "uart" else "echo"};
  uart = component.identity.vendor == "anana" && component.identity.library == "uart" && component.identity.name == "uart-115200" && component.identity.version == "1";
  buttonDefinition = import ../../hardware/components/user-io/button-component.nix;
  button = component.identity == buttonDefinition.identity;
  validPort = p: (builtins.elem p.protocol [ "registered-sample-v1" "registered-vector-v1" ] || ((uart || button) && p.protocol == "async-pin-v1" && p.direction == "input" && p.width == 1 && p.register == (if button then "sync_meta" else "meta"))) && p.clock == builtins.head (builtins.attrNames component.clocks) && p.register != null && builtins.hasAttr p.register registers && p.width == registers.${p.register}.width && p.initialization == registers.${p.register}.initialization && (p.protocol != "registered-sample-v1" || (p.width == 1 && p.initialization.bits == "0"));
  elaboration = pkgs.runCommand "fpga-component-${component.identity.name}-elaborate" {
  nativeBuildInputs = [ pkgs.python312 pkgs.yosys ] ++ lib.optionals isPython [ pkgs.ghdl pkgs.yosys-ghdl packages.pipelinec-simulation-environment ];
} ''
  export HOME="$TMPDIR"
  export PYPELINEC_CACHE_DIR="$TMPDIR/cache"
  ${lib.optionalString isPython ''
    export GHDL_PREFIX=${pkgs.ghdl}/lib/ghdl
    export COMPONENT_GHDL_PLUGIN=${pkgs.yosys-ghdl}/share/yosys/plugins/ghdl.so
  ''}
  python3 ${./component-netlist.py} elaborate ${request} ${source} "$out"
'';
in
assert !button || (component == buttonDefinition && viewName == "pypeline" && effective == {});
assert !uartFamily || (component.identity == uartDefinition.identity && component.ports == uartDefinition.ports && component.clocks == uartDefinition.clocks && component.registers == uartDefinition.registers && view.format == "pipelinec" && effective == {});
assert backend == "openxc7" && builtins.elem backend view.backends;
assert builtins.match "xc7[a-z0-9]+-[123]" part != null;
assert (if uart || button then component.kind == "integration" && component.integration == [ "external" "cdc" ] else component.kind == "logic" && component.integration == []) && component.clockInteraction == null;
assert builtins.length (builtins.attrNames component.clocks) == 1 && clock.edge == "rising" && clock.reset.kind == "none";
assert builtins.length component.registers == builtins.length (builtins.attrNames registers) && builtins.all validRegister component.registers;
assert builtins.length (builtins.attrValues component.ports) == builtins.length (lib.unique (map (p: p.register) (builtins.attrValues component.ports)));
assert clock.reset == { kind = "none"; port = null; active = null; release = null; } && clock.rateHz > 0;
assert !(builtins.hasAttr clock.port component.ports);
assert builtins.all validPort (builtins.attrValues component.ports);
assert builtins.elem view.format [ "verilog" "systemverilog" "pipelinec" ];
assert view.sources != [] && lib.unique view.sources == view.sources;
assert identifier view.top && identifier clock.port && builtins.all identifier (builtins.attrNames component.ports);
assert builtins.all (n: identifier n && builtins.hasAttr n view.parameters && builtins.typeOf parameters.${n} == builtins.typeOf view.parameters.${n}) (builtins.attrNames parameters);
assert !isPython || effective == {};
pkgs.runCommand "fpga-component-${component.identity.name}-${backend}" {
  nativeBuildInputs = [ pkgs.python312 pkgs.yosys ];
  passthru = { inherit contract request elaboration; };
} ''
  python3 ${./component-netlist.py} map ${request} ${elaboration} "$out"
''
