{ pkgs, packages }:
let
  inherit (pkgs) lib;
  result = import ./user-io-contracts.nix { inherit lib; };
  mapped = packages.component--user-io;
  plan = (import ../machines/user-io.nix { inherit lib; }).plan;
  planFile = pkgs.writeText "user-io-plan.json" (builtins.toJSON plan);
  reference = (import ../lib/sources.nix { inherit lib; }).select {
    root = ../..; name = "user-io-reference"; files = map (n: "tools/fpgatool/examples/hardware/${n}.py") [ "led_chaser" "buttons" "__init__" ];
  };
  rtl = map (r: "${mapped.source}/${r.path}") result.generated.manifest.sources;
in pkgs.runCommand "fpga-user-io-check" {
  nativeBuildInputs = [ packages.pipelinec-simulation-environment pkgs.iverilog pkgs.python312 ];
} ''
  export HOME="$TMPDIR"
  export PYPELINEC_CACHE_DIR="$TMPDIR/cache"
  mkdir -p "$PYPELINEC_CACHE_DIR"
  export PYPELINE_SIM_SOFT_OPS=none
  pipelinec-python ${./user-io-native.py} ${reference} > vectors.txt
  iverilog -g2012 -s user_io_tb -o sim ${mapped}/button.v ${lib.concatStringsSep " " rtl} ${mapped}/integration.v ${./user-io-tb.v}
  vvp sim
  python3 ${./verify-user-io-pins.py} ${planFile} ${mapped}/integration.json ${../../tools/fpgatool/boards/basys3/pins.xdc}
  mkdir "$out"
  cp vectors.txt "$out/"
  cp ${mapped}/receipt.json "$out/"
  printf '%s\n' ${mapped} > "$out/mapped-path.txt"
''
