{ pkgs, packages }:
let
  inherit (pkgs) lib;
  a = packages.component--fixture-a;
  b = packages.component--fixture-b;
  c = packages.component--fixture-c;
  p = packages.component--registered-inverter;
  fixture = (import ../machines/additive-fixture.nix { inherit lib; }).plans.ABC.components;
  rejects = x: !(builtins.tryEval (builtins.deepSeq x.drvPath true)).success;
  incompatible = b.override { backend = "vivado"; };
  multicl = b.override { component = fixture.b // { clocks = fixture.b.clocks // { second = fixture.b.clocks.sys_clk; }; }; };
  changedInterface = b.override { component = fixture.b // { identity = fixture.b.identity // { version = "2"; }; }; };
in assert rejects incompatible;
   assert rejects multicl;
   assert changedInterface.drvPath != b.drvPath;
   assert lib.length (lib.unique (map (d: d.drvPath) [ a b c p ])) == 4;
   pkgs.runCommand "fpga-component-synthesis-check" { nativeBuildInputs = [ pkgs.python312 pkgs.yosys pkgs.iverilog ]; } ''
     python3 ${./verify-components.py} ${../packages/component-netlist.py} ${pkgs.yosys}/share/yosys/xilinx/cells_sim.v ${a.request} ${a} ${b.request} ${b} ${c.request} ${c} ${p.request} ${p}
     mkdir "$out"
     printf '%s\n' ${a} ${b} ${c} ${p} ${a.elaboration} ${b.elaboration} ${c.elaboration} ${p.elaboration} > "$out/component-paths.txt"
     printf '%s\n' 'mapped cycle and receipt checks passed' > "$out/result.txt"
   ''
