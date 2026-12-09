# Dependency identities for the real production constructors, without builds.
{ pkgs, packages, recipe }:
let
  p = packages.raster-engine--runtime--prepare;
  e = packages.raster-engine--runtime--elaborate;
  m = packages.raster-engine--runtime--map;
  r = packages.raster-engine--runtime--route;
  a = packages.raster-engine--runtime--accept;
  b = packages.raster-engine--runtime--bitstream;
  different = x: y: x.drvPath != y.drvPath;
  changedSource = pkgs.writeText "different-raster-source" "preparation identity probe";
  e2 = e.override { source = changedSource; };
  m2 = m.override { elaboration = e2; };
  r2 = r.override { mapped = m2; };
  changedSeed = r.override { seed = 5; };
  changedDB = r.override { timingDatabase = { model = "pinned-default"; chipdb = packages.basys3-chipdb; }; };
  changedAcceptance = a.override { routed = changedSeed; };
in
assert recipe.implementation.route.seed == 4;
assert recipe.implementation.fixed_elaboration;
assert recipe.implementation.timing_model == "rfv2-corrected";
assert recipe.implementation.buffer_parity;
assert recipe.acceptance.clocks == { clk_148p5 = 148.5; clk_74p25 = 74.25; jtag_drck = 12.0; jtag_update = 12.0; };
assert e.drvPath == (e.override { source = p; }).drvPath;
assert different e e2 && different m m2 && different r r2;
assert different r changedSeed && different r changedDB;
assert different a changedAcceptance && different b (b.override { routed = changedSeed; accepted = changedAcceptance; });
assert b.drvPath == packages.raster-engine--runtime.drvPath;
true
