{ lib }:
let
  fixture = import ../machines/additive-fixture.nix { inherit lib; };
  evaluate = import ../lib/strict-additive.nix { inherit lib; };
  plans = fixture.plans;
  v = evaluate { inherit plans; backend = "vivado"; };
  o = evaluate { inherit plans; backend = "openxc7"; };
  reject = args: !(builtins.tryEval (builtins.deepSeq (evaluate args) true)).success;
  a = v.stages.A; ab = v.stages.AB; abc = v.stages.ABC;
in
assert a.dependencies == [] && ab.dependencies == [ "A" ] && abc.dependencies == [ "AB" ];
assert a.manifest.parentImplementationSha256 == null && a.manifest.parentManifestSha256 == null;
assert ab.manifest.parentManifestSha256 == a.manifestSha256 && abc.manifest.parentManifestSha256 == ab.manifestSha256;
assert ab.manifest.parentImplementationSha256 == a.manifest.implementation.sha256 && abc.manifest.parentImplementationSha256 == ab.manifest.implementation.sha256;
assert v.execution == "replay-only" && v.fallback == null && v.status == "requires-local-admission";
assert o.status == "rejected" && o.stages == {} && o.fallback == null;
assert reject { inherit plans; backend = "unknown"; };
assert reject { backend = "vivado"; plans = plans // { ABC = plans.ABC // { links = {}; }; }; };
assert reject { backend = "vivado"; plans = plans // { AB = plans.A; }; };
assert reject { backend = "vivado"; plans = plans // { ABC = plans.ABC // { placement = { groups = { fake = {}; }; }; }; }; };
true
