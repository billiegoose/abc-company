# Stage-relevant inputs only; no route seed or qualification policy.
{ pkgs, compiler, python, tools, pythonPath, chipdb, xray, ghdlPlugin
, source, entry, constraints, board, part, chipdbName, synthesis, toolchainIdentity
, fixedElaboration ? false, characterizationBackend ? "openxc7", preparedSource ? false }:
let
  inherit (pkgs) lib;
  # Keep the stage source independent of unrelated repository changes.
  adapter = builtins.path {
    name = "openxc7-elaboration-adapter";
    path = ../../toolchains/fpgatool/toolchain/openxc7;
    filter = path: type: type == "directory" || builtins.elem (baseNameOf path) [ "stage.py" "elaborate.sh" ];
  };
  publisher = ./publish-rtl.py;
  options = {
    inherit entry synthesis board fixedElaboration;
    compilerBackend = "open_tools";
    characterizationBackend = if !fixedElaboration then characterizationBackend else null;
    characterizationSeed = if !fixedElaboration then 1 else null;
    jobs = 1;
    timingModel = "pinned-default";
  };
  receipt = pkgs.writeText "elaboration-inputs.json" (builtins.toJSON ({
    schema = 1;
    stage = "elaborate";
    backend = "openxc7";
    system = pkgs.stdenv.hostPlatform.system;
    device = part;
    inherit options;
    tools = { inherit compiler python pythonPath chipdb xray ghdlPlugin; executables = tools; pins = toolchainIdentity; };
  } // lib.optionalAttrs preparedSource { preparation = { storePath = source; }; }));
in assert builtins.elem synthesis [ "explicit-registers" "auto-pipelined" ];
   assert builtins.isBool fixedElaboration;
   assert !fixedElaboration || synthesis == "explicit-registers";
   assert characterizationBackend == "openxc7";
   pkgs.runCommand "fpga-elaborate-${synthesis}" {
     nativeBuildInputs = [ python ];
   } ''
     export HOME="$TMPDIR"
     ${python}/bin/python3 -I ${adapter}/stage.py elaborate \
       --scratch "$TMPDIR/scratch" --output "$TMPDIR/native" \
       --source-root ${source} --source ${source}/${entry} \
       --compiler ${compiler} --python ${python}/bin/python3 --prepatched \
       --tool-path ${lib.makeBinPath tools} --python-path ${lib.escapeShellArg pythonPath} \
       --constraints ${constraints} --part ${lib.escapeShellArg part} \
       --chipdb ${chipdb}/${chipdbName} --xray-db ${xray} --ghdl-plugin ${ghdlPlugin} \
       ${lib.concatStringsSep " " (lib.optional (synthesis == "explicit-registers") "--comb" ++ lib.optional fixedElaboration "--fixed-only")} \
       > "$TMPDIR/elaboration.log" 2>&1 || { cat "$TMPDIR/elaboration.log"; exit 1; }
     ${python}/bin/python3 -I ${publisher} "$TMPDIR/native/pipelinec" "$out" \
       ${receipt} ${source} ${constraints} ${compiler}/compiler-identity.json \
       ${adapter} "$TMPDIR/elaboration.log"
   ''
