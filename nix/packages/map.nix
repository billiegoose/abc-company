{ pkgs, elaboration, part, yosys, ghdl, ghdlPlugin, python, config ? {
  transforms = []; padding_names = []; padding_marked_names = []; padding_count = null; buffer_parity = false;
} }:
let
  inherit (pkgs) lib;
  adapter = import ./openxc7-adapter.nix { stage = "map"; };
  bridge = ./implementation-bundle.py;
  tools = [ yosys ghdl python pkgs.bash pkgs.coreutils ];
  order = [ "pad-bram-data-lanes" "normalize-xc7" "buffer-bram-inputs" ];
  selected = name: builtins.elem name config.transforms;
  receipt = pkgs.writeText "mapping-inputs.json" (builtins.toJSON {
    schema = 1; stage = "map"; backend = "openxc7";
    system = pkgs.stdenv.hostPlatform.system; device = part;
    options = config;
    tools = { inherit yosys ghdl ghdlPlugin python adapter bridge; };
  });
in assert config.transforms == builtins.filter selected order;
   assert !selected "buffer-bram-inputs" || selected "normalize-xc7";
   assert !config.buffer_parity || selected "buffer-bram-inputs";
   assert (if selected "pad-bram-data-lanes" then builtins.isInt config.padding_count && config.padding_count > 0 && (config.padding_names != [] || config.padding_marked_names != [])
           else config.padding_count == null && config.padding_names == [] && config.padding_marked_names == []);
   pkgs.runCommand "fpga-map-openxc7" { nativeBuildInputs = [ python ]; } ''
     ${python}/bin/python3 -I ${bridge} prepare map ${elaboration} "$TMPDIR/input" ${lib.escapeShellArg part}
     ${python}/bin/python3 -I ${adapter}/toolchain/openxc7/stage.py map \
       --scratch "$TMPDIR/scratch" --output "$TMPDIR/native" --input "$TMPDIR/input" \
       --tool-path ${lib.makeBinPath tools} --ghdl-prefix ${ghdl}/lib/ghdl --ghdl-plugin ${ghdlPlugin} \
       ${lib.optionalString (config.transforms != []) "--transforms ${lib.escapeShellArg (builtins.toJSON config)}"} \
       > "$TMPDIR/map.log" 2>&1 || { cat "$TMPDIR/map.log"; exit 1; }
     ${python}/bin/python3 -I ${bridge} publish map ${elaboration} "$TMPDIR/native" "$out" ${receipt} "$TMPDIR/map.log"
   ''
