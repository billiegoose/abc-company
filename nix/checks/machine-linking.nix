{ pkgs, packages }:
let
  inherit (pkgs) lib;
  variants = lib.concatMap (prefix: map (mode: {
    inherit prefix mode;
    package = packages."machine--${prefix}--${mode}";
  }) [ "linked" "monolithic-control" ]) [ "a" "ab" "abc" "abcreplacement" ];
  abc = packages.machine--abc--linked;
  replacement = packages.machine--abcreplacement--linked;
  equal = a: b: a.drvPath == b.drvPath;
  matrix = pkgs.writeText "machine-linking-matrix.json" (builtins.toJSON (map (v: {
    inherit (v) prefix mode;
    inherit (v.package) mapped routed accepted;
    packed = v.package;
  }) variants));
  bridge = lib.fileset.toSource { root = ../packages; fileset = lib.fileset.unions [ ../packages/link-machine.py ../packages/component-netlist.py ../packages/implementation-bundle.py ]; };
in assert equal abc.components.u_a replacement.components.u_a;
   assert equal abc.components.u_c replacement.components.u_c;
   assert !(equal abc.components.u_b replacement.components.u_b);
   assert !(equal abc.components.u_b.elaboration replacement.components.u_b.elaboration);
   assert builtins.all (stage: !(equal abc.${stage} replacement.${stage})) [ "mapped" "routed" "accepted" ];
   assert !(equal abc replacement);
   pkgs.runCommand "fpga-machine-linking-check" { nativeBuildInputs = [ pkgs.python312 pkgs.yosys pkgs.iverilog ]; } ''
     python3 -B ${./verify-machine-linking.py} ${bridge}/link-machine.py ${pkgs.yosys}/share/yosys/xilinx/cells_sim.v ${matrix} ${../../platform/fpgatool/experiments/additive/layers_tb.v} "$out"
   ''
