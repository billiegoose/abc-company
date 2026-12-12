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
    files = map (p: "tools/fpgatool/" + p) [
      "simulation/compiled.py" "simulation/vga.py" "simulation/elaborate.py"
      "simulation/capture.py" "simulation/vendor/vga-monitor-sim/vga_monitor.cpp"
      "fpgatool.py" "applepie.py"
    ];
  };
  driverSupport = (import ../lib/sources.nix { inherit lib; }).select {
    root = ../..;
    name = "hdl-simulation-driver";
    files = [ "tools/fpgatool/simulation/compiled.py" "tools/fpgatool/simulation/vga.py" ];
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
    export PYTHONPATH="${compiler}/src:${compiler}/include/pypeline:${source}/${builtins.dirOf entry}:${source}/tools/fpgatool/examples"
    export PYPELINEC_YOSYS_GHDL_PLUGIN="${pkgs.yosys-ghdl}/share/yosys/plugins/ghdl.so"
    ${lib.concatStringsSep "\n" (lib.mapAttrsToList (k: v: "export ${k}=${lib.escapeShellArg v}") environment)}
    ${python}/bin/python3 ${../../tools/fpgatool/simulation/elaborate.py} \
      ${source}/${entry} "$out" > "$out/elaboration.log" 2>&1 || { cat "$out/elaboration.log"; exit 1; }
    cp ${inputs} "$out/inputs.json"
    cp ${compiler}/compiler-identity.json "$out/compiler-identity.json"
  '';
  executable = pkgs.runCommand "fpga-hdl-simulator" {
    nativeBuildInputs = [ pkgs.verilator pkgs.gnumake pkgs.gcc python ];
  } ''
    export PYTHONPATH=${driverSupport}/tools/fpgatool PYTHONDONTWRITEBYTECODE=1
    python3 -c 'from simulation.compiled import driver_source; from pathlib import Path; Path("driver.cpp").write_text(driver_source(Path("${elaboration}/top.v").read_text()))'
    verilator --cc --exe --top-module top --Mdir obj -Wno-fatal -O3 --preproc-token-limit 1000000 \
      -CFLAGS '-O3 -std=c++14' ${elaboration}/top.v "$PWD/driver.cpp" \
      ${../../tools/fpgatool/simulation/vendor/vga-monitor-sim/vga_monitor.cpp}
    make -C obj -f Vtop.mk -j "$NIX_BUILD_CORES"
    mkdir -p "$out/bin"
    cp obj/Vtop "$out/bin/simulator"
    cp driver.cpp "$out/driver.cpp"
    cp ${pkgs.writeText "simulation-compilation-inputs.json" (builtins.toJSON {
      inherit elaboration;
      verilator = toString pkgs.verilator;
      cxx = toString pkgs.gcc;
      driverSource = "${driverSupport}/tools/fpgatool/simulation/compiled.py";
      monitor = ../../tools/fpgatool/simulation/vendor/vga-monitor-sim/vga_monitor.cpp;
    })} "$out/compilation-inputs.json"
    cp ${inputs} "$out/inputs.json"
    printf '%s\n' '${elaboration}' > "$out/elaboration"
  '';
in assert builtins.all (k: k == "FPGATOOL_FONT_RELOAD_CAPTURE") (builtins.attrNames environment);
{ inherit elaboration executable support python; }
