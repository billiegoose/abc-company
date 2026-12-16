{ pkgs, pipelinec, simulationShell, openxc7Shell, openxc7Packages }:
let
  inherit (pkgs) lib;
  pin = (builtins.fromTOML (builtins.readFile ../../toolchains/fpgatool/toolchain.lock.toml)).pipelinec;
  patchDir = ../../toolchains/fpgatool/toolchain/patches;
  nativeClock = "pypeline-native-clock-wires.patch";
  factory = "pypeline-sim-factory-annotations.patch";
  boolop = "pypeline-boolop-instance-names.patch";
  snapshot = "pipelinec-timing-snapshot-memory.patch";
  board = [ nativeClock boolop snapshot ];
  prepare = profile: names:
    let
      patches = map (name: patchDir + "/${name}") names;
      identity = pkgs.writeText "pipelinec-${profile}-identity.json" (builtins.toJSON {
        schema = 1;
        inherit profile;
        inherit (pin) repo rev;
        inherit (pipelinec) narHash;
        patches = map (name: {
          inherit name;
          sha256 = builtins.hashFile "sha256" (patchDir + "/${name}");
        }) names;
      });
    in assert pipelinec.rev == pin.rev;
      pkgs.runCommand "pipelinec-${profile}-${builtins.substring 0 12 pin.rev}" {
        nativeBuildInputs = [ pkgs.patch ];
        passthru = { inherit identity; };
      } ''
        mkdir -p "$out"
        cp -R ${pipelinec}/. "$out/"
        chmod -R u+w "$out"
        ${lib.concatMapStringsSep "\n" (patch: ''
          patch --batch --forward --fuzz=0 -p1 -d "$out" < ${patch}
        '') patches}
        cp ${identity} "$out/compiler-identity.json"
      '';
  simulation = prepare "simulation" [ nativeClock factory boolop snapshot ];
  boardCompiler = prepare "board" board;
  vivadoCompiler = prepare "vivado" (board ++ [ "pipelinec-vivado-local-threads.patch" ]);
  environment = profile: compiler: tools: extraArgs:
    pkgs.runCommand "pipelinec-${profile}-environment" {
      nativeBuildInputs = [ pkgs.makeWrapper ];
      passthru = { inherit compiler; python = simulationShell.simulationPython; };
    } ''
      mkdir -p "$out/bin"
      makeWrapper ${simulationShell.simulationPython}/bin/python3 "$out/bin/pipelinec-python" \
        --set PYTHONPATH '${compiler}/src:${compiler}/include/pypeline${lib.optionalString (profile == "board") (":" + openxc7Shell.openxc7PythonPath)}' \
        --set PATH ${lib.makeBinPath (tools ++ [ pkgs.bash pkgs.coreutils pkgs.gnugrep pkgs.gnused pkgs.gawk pkgs.findutils ])} \
        --set PYPELINEC_YOSYS_GHDL_PLUGIN '${pkgs.yosys-ghdl}/share/yosys/plugins/ghdl.so' \
        --set PYTHONDONTWRITEBYTECODE 1 \
        --set PYTHONNOUSERSITE 1 \
        --set FPGA_TOOL_PIPELINEC_PYTHON "$out/bin/pipelinec-python" \
        --run 'test -n "$PYPELINEC_CACHE_DIR" || { echo "PYPELINEC_CACHE_DIR must identify a private writable cache" >&2; exit 1; }' \
        ${extraArgs}
    '';
in {
  pipelinec-board = boardCompiler;
  pipelinec-vivado = vivadoCompiler;
  pipelinec-simulation = simulation;
  pipelinec-simulation-environment = environment "simulation" simulation simulationShell.nativeBuildInputs "";
  # Only redistributable execution inputs; Vivado stays outside the store.
  pipelinec-vivado-environment = pkgs.runCommand "pipelinec-vivado-environment" {} ''
    mkdir -p "$out"
    ln -s ${vivadoCompiler} "$out/compiler"
    ln -s ${simulationShell.simulationPython} "$out/python"
    printf '%s\n' '${lib.makeBinPath (simulationShell.nativeBuildInputs ++ [ pkgs.bash pkgs.coreutils pkgs.gnugrep pkgs.gnused pkgs.gawk pkgs.findutils ])}' > "$out/tool-path"
  '';
  pipelinec-board-environment = environment "board" boardCompiler
    (simulationShell.nativeBuildInputs ++ openxc7Shell.nativeBuildInputs) ''
      --set NEXTPNR_XILINX_DIR '${openxc7Packages.nextpnr-compat}' \
      --set NEXTPNR_XILINX_PYTHON_DIR '${openxc7Packages.nextpnr-patched}/share/nextpnr' \
      --set PRJXRAY_DB_DIR '${openxc7Packages.nextpnr-patched}/share/nextpnr/external/prjxray-db' \
      --set PRJXRAY_PYTHON_DIR '${openxc7Shell.prjxray}/usr/share/python3/' \
      --set PYPY3 '${pkgs.pypy310}/bin/pypy3.10' \
      --set FPGA_TOOL_CHIPDB_DIR '${openxc7Packages.basys3-chipdb}'
    '';
}
