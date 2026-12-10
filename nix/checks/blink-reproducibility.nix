# Change only derivation identity to force independent stage execution.
{ pkgs, packages }:
let
  e = packages.examples--blink--elaborate;
  m = packages.examples--blink--map;
  r = packages.examples--blink--route;
  a = packages.examples--blink--accept;
  b = packages.examples--blink--bitstream;
  e2 = e.overrideAttrs (old: { name = old.name + "-independent-replay"; });
  m2 = m.override { elaboration = e2; };
  r2 = r.override { mapped = m2; };
  a2 = a.override { mapped = m2; routed = r2; };
  b2 = b.override { mapped = m2; routed = r2; accepted = a2; };
in assert e.drvPath != e2.drvPath;
   assert m.drvPath != m2.drvPath;
   assert r.drvPath != r2.drvPath;
   assert a.drvPath != a2.drvPath;
   assert b.drvPath != b2.drvPath;
   pkgs.runCommand "blink-reproducibility-check" { nativeBuildInputs = [ pkgs.python312 ]; } ''
     python3 -B ${./compare-blink-rebuild.py} "$out" ${e} ${m} ${r} ${a} ${b} ${e2} ${m2} ${r2} ${a2} ${b2}
   ''
