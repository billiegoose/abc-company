# Reusable as-written HDL stages. No placement, routing or board build.
{ pkgs, packages, toolchain, system }:
{ source, entry, environment ? {} }:
let
  inherit (pkgs) lib;
  sim = toolchain.devShells.${system}.simulation;
  python = sim.simulationPython;
  compiler = packages.pipelinec-simulation;
  support = (import ../lib/sources.nix { inherit lib; }).select {
    root = ../..;
    name = "hdl-simulation-support";
    files = map (p: "platform/fpgatool/" + p) [
      "simulation/receiver.py" "simulation/vga.py" "simulation/capture.py"
    ];
  };
  driverSupport = (import ../lib/sources.nix { inherit lib; }).select {
    root = ../..;
    name = "hdl-simulation-driver";
    files = [ "platform/fpgatool/simulation/driver.py" ];
  };
  inputs = pkgs.writeText "simulation-inputs.json" (builtins.toJSON {
    schema = 1;
    inherit source entry environment compiler;
    compilerIdentity = "${compiler}/compiler-identity.json";
    python = toString python;
    yosys = toString pkgs.yosys;
    ghdlPlugin = "${pkgs.yosys-ghdl}/share/yosys/plugins/ghdl.so";
    semantics = "as-written; fixed pipeline cuts; no board implementation";
  });
  elaboration = pkgs.runCommand "fpga-simulation-elaborate" {
    nativeBuildInputs = sim.nativeBuildInputs;
  } ''
    mkdir -p "$out"
    export HOME="$TMPDIR" PYTHONDONTWRITEBYTECODE=1
    export PYPELINEC_CACHE_DIR="$TMPDIR/compiler-cache"
    export PYTHONPATH="${compiler}/src:${compiler}/include/pypeline:${source}/${builtins.dirOf entry}:${source}/platform/fpgatool/examples:${source}/hardware/python:${source}/hardware/boards/basys3/python:${source}/projects/anana-i"
    export PYPELINEC_YOSYS_GHDL_PLUGIN="${pkgs.yosys-ghdl}/share/yosys/plugins/ghdl.so"
    ${lib.concatStringsSep "\n" (lib.mapAttrsToList (k: v: "export ${k}=${lib.escapeShellArg v}") environment)}
    ${python}/bin/python3 ${../../platform/fpgatool/simulation/elaborate.py} \
      ${source}/${entry} "$out" > "$out/elaboration.log" 2>&1 || { cat "$out/elaboration.log"; exit 1; }
    cp ${inputs} "$out/inputs.json"
    cp ${compiler}/compiler-identity.json "$out/compiler-identity.json"
  '';
  executable = pkgs.runCommand "fpga-hdl-simulator" {
    nativeBuildInputs = [ pkgs.verilator pkgs.gnumake pkgs.gcc python ];
  } ''
    export PYTHONPATH=${driverSupport}/platform/fpgatool PYTHONDONTWRITEBYTECODE=1
    python3 -c 'from simulation.driver import driver_source; from pathlib import Path; Path("driver.cpp").write_text(driver_source(Path("${elaboration}/top.v").read_text()))'
    verilator --cc --exe --top-module top --Mdir obj -Wno-fatal -O3 --preproc-token-limit 1000000 \
      -CFLAGS '-O3 -std=c++14' ${elaboration}/top.v "$PWD/driver.cpp" \
      ${../../platform/fpgatool/simulation/vendor/vga-monitor-sim/vga_monitor.cpp}
    make -C obj -f Vtop.mk -j "$NIX_BUILD_CORES"
    mkdir -p "$out/bin"
    cp obj/Vtop "$out/bin/simulator"
    cp driver.cpp "$out/driver.cpp"
    cp ${pkgs.writeText "simulation-compilation-inputs.json" (builtins.toJSON {
      inherit elaboration;
      verilator = toString pkgs.verilator;
      cxx = toString pkgs.gcc;
      driverSource = "${driverSupport}/platform/fpgatool/simulation/driver.py";
      monitor = ../../platform/fpgatool/simulation/vendor/vga-monitor-sim/vga_monitor.cpp;
    })} "$out/compilation-inputs.json"
    cp ${inputs} "$out/inputs.json"
    printf '%s\n' '${elaboration}' > "$out/elaboration"
  '';
in assert builtins.all (k: k == "FPGATOOL_FONT_RELOAD_CAPTURE") (builtins.attrNames environment);
{ inherit elaboration executable support python; }
