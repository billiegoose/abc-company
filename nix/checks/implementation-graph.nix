# Compare actual Linux derivation identities, not a mocked dependency graph.
{ pkgs, packages }:
let
  e = packages.fpgatool--blink--elaborate;
  m = packages.fpgatool--blink--map;
  r = packages.fpgatool--blink--route;
  a = packages.fpgatool--blink--accept;
  b = packages.fpgatool--blink--bitstream;
  changedAcceptance = a.override { routed = changedSeed; };
  different = a: b: a.drvPath != b.drvPath;
  mapFrom = elaboration: m.override { inherit elaboration; };
  routeFrom = mapped: r.override { inherit mapped; };
  changedCompiler = e.override { compiler = pkgs.writeText "alternate-compiler" "identity probe"; };
  changedDB = pkgs.writeText "alternate-chipdb" "identity probe";
  changedCharacterizationDB = e.override { chipdb = changedDB; };
  changedMap = m.override { config = { transforms = [ "normalize-xc7" ]; padding_names = []; padding_marked_names = []; padding_count = null; buffer_parity = false; }; };
  changedRouter = r.override { router = pkgs.writeText "alternate-router" "identity probe"; };
  changedFinalDB = r.override { timingDatabase = { model = "pinned-default"; chipdb = changedDB; }; };
  corrected = import ../packages/timing-database.nix { inherit pkgs; nextpnr = packages.nextpnr-patched; defaultChipdb = packages.basys3-chipdb; model = "rfv2-corrected"; };
  seed = (builtins.fromTOML (builtins.readFile ../../tools/fpgatool/targets/blink/target.toml)).implementation.route.seed;
  changedSeed = r.override { seed = if seed == 1 then 2 else 1; };
in
assert different r changedSeed;
assert different a changedAcceptance;
assert different b (b.override { accepted = changedAcceptance; });
assert different b (b.override { routed = changedSeed; });
assert b.drvPath == packages.fpgatool--blink.drvPath;
assert different m changedMap && different r (routeFrom changedMap);
assert different e changedCompiler && different m (mapFrom changedCompiler) && different r (routeFrom (mapFrom changedCompiler));
assert different e changedCharacterizationDB && different m (mapFrom changedCharacterizationDB) && different r (routeFrom (mapFrom changedCharacterizationDB));
assert different r changedRouter && different r changedFinalDB;
assert different r (r.override { timingDatabase = corrected; });
# A route-only override is not an argument to either upstream constructor.
assert e.drvPath == (e.override {}).drvPath && m.drvPath == (m.override {}).drvPath;
true
