{ pkgs, button }:
let
  inherit (pkgs) lib;
  plan = (import ../machines/user-io.nix { inherit lib; }).plan;
  generated = (import ../lib { inherit lib; }).generateMachine { inherit plan; top = "user_io"; componentElaboration = true; };
  artifact = file: pkgs.writeText file generated.files.${file};
  source = (import ../lib/sources.nix { inherit lib; }).select {
    root = ../..; files = map (r: r.path) generated.manifest.sources; name = "user-io-rtl";
  };
  sources = map (r: "${source}/${r.path}") generated.manifest.sources;
in pkgs.runCommand "fpga-user-io-openxc7" {
  nativeBuildInputs = [ pkgs.python312 pkgs.yosys ];
  passthru = { inherit generated source; };
} ''
  mkdir "$out"
  python3 ${./prepare-user-io-button.py} ${button.elaboration} button.json
  yosys -Q -T -p 'read_json button.json; hierarchy -check -top button_events; setattr -set keep 1 w:meta w:sampled; opt -full; clean; write_verilog -noattr button.v' > button-export.log
  yosys -Q -T -p 'read_json button.json; read_verilog ${lib.concatStringsSep " " sources} ${artifact "integration.v"}; hierarchy -check -top user_io; synth_xilinx -flatten -abc9 -family xc7 -top user_io -noiopad -noclkbuf; delete t:$scopeinfo; check -assert; write_json mapped.json; write_verilog -noattr mapped.v' > synthesis.log
  python3 ${../checks/verify-user-io-map.py} ${artifact "integration.json"} mapped.json "$out/receipt.json"
  cp mapped.json mapped.v button.v button-export.log synthesis.log "$out/"
  cp ${artifact "integration.v"} "$out/integration.v"
  cp ${artifact "integration.json"} "$out/integration.json"
  cp ${artifact "constraints.xdc"} "$out/constraints.xdc"
''
