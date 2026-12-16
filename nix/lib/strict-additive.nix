# A closed, historical checkpoint strategy. Evaluation is not admission.
{ lib }:
{ backend, plans }:
let
  fixture = ../../platform/fpgatool/experiments/additive;
  indexPath = fixture + "/sequential-evidence.json";
  index = builtins.fromJSON (builtins.readFile indexPath);
  chain = index.vivado.standalone_chain;
  reviewed = chain.round_two_admission;
  guarded = index.openxc7.guarded_continuation;
  canonical = (import ../machines/additive-fixture.nix { inherit lib; }).plans;
  hash = value: builtins.hashString "sha256" (builtins.toJSON value);
  directories = { A = "prepared-a"; AB = "chain-ab"; ABC = "chain-abc"; };
  root = "task22/standalone.ESEwwPd0";
  ref = entries: file: let matches = builtins.filter (r: r.file == file) entries;
    in assert builtins.length matches == 1; builtins.head matches;
  inputs = chain.inputs // reviewed.inputs;
  sourceHashes = builtins.mapAttrs (name: _: builtins.hashFile "sha256" (fixture + "/${name}")) inputs;
  reservations = builtins.fromJSON (builtins.readFile (fixture + "/reservations-vivado.json"));
  componentHashes = lib.genAttrs [ "a" "b" "c" ] (name: builtins.hashFile "sha256" (../../hardware/components/additive-fixture + "/layer_${name}.v"));
  reviewedMachineHashes = {
    A = "f1ee31baa078fb17bfc852e4609e9025b846548a651b93daf31ce77234f3c19b";
    AB = "d2ffdcc1d8fbf7317073e38234023be2094453a419f3ff9d05a009329323fb89";
    ABC = "9086011f290c7b074d6b4fa735c8ff3b41e7812fa7ea24d0decba5ebec2eca54";
  };
  # Only these three source names were relocated by the repository migration.
  # Restore their original spelling for historical replay identity, not for
  # current compilation. All other plan fields and content checks stay exact.
  historicalPaths = builtins.listToAttrs (map (name: {
    name = "hardware/components/additive-fixture/layer_${name}.v";
    value = "nix/hardware/additive-fixture/layer_${name}.v";
  }) [ "a" "b" "c" ]);
  historicalView = view: view // {
    sources = map (source: historicalPaths.${source} or source) view.sources;
  };
  historicalPlan = plan: plan // {
    components = builtins.mapAttrs (_: component: component // {
      views = builtins.mapAttrs (_: historicalView) component.views;
    }) plan.components;
    instances = builtins.mapAttrs (_: instance: instance // {
      selectedView = historicalView instance.selectedView;
    }) plan.instances;
  };
  machineHashes = builtins.mapAttrs (_: plan: hash ((historicalPlan plan) // { backend = "vivado"; })) plans;
  # Provenance of the retained experiment, not the current production compiler.
  # Actual replay separately requires this original lock; upgrading shared
  # builds must neither rewrite the old manifests nor requalify their evidence.
  decoderLockSha256 = "daa9d4e8f602c760ba509015f7122fc2af1d6643775109c1ce2e22ba79c0eeeb";
  common = {
    schema = 1;
    strategy = "strict-additive-v1";
    backend = "vivado";
    part = "xc7a35tcpg236-1";
    toolchain = { inherit (index.vivado) version runtime_image; inherit (reservations) device_file_sha256; inherit decoderLockSha256; };
    logicalContractSha256 = inputs."ownership.example.json";
    reservationSha256 = inputs."reservations-vivado.json";
    attachmentGrants = reservations.bindings;
    protectedSites = reservations.reserved_sites;
    configurationOwnership = "reviewed-conservative-tile-and-pip-masks-v1";
    evidenceIndexSha256 = builtins.hashFile "sha256" indexPath;
    reviewedAdmission = reviewed.admission;
    inherit sourceHashes componentHashes;
    originalRuntime = ref chain.artifacts "${root}/runtime.txt";
    templates = ref chain.planning.artifacts "${root}/prebound-templates.tsv";
    specimen = ref chain.planning.artifacts "${root}/specimen.tsv";
  };
  make = prefix: parent:
    let dir = "${root}/${directories.${prefix}}";
        artifacts = chain.stages.${prefix} ++ reviewed.stages.${directories.${prefix}};
        manifest = common // {
          inherit prefix;
          machineSha256 = machineHashes.${prefix};
          effectiveConstraintsOrigin = if prefix == "A" then "reopened-exact-a-before-ab" else "combined-native-export";
          implementation = ref artifacts "${dir}/routed.dcp";
          bitstream = ref artifacts "${dir}/output.bit";
          effectiveConstraints = if prefix == "A" then ref chain.stages.AB "${root}/chain-ab/effective.xdc" else ref artifacts "${dir}/combined/effective.xdc";
          inventory = ref artifacts (if prefix == "A" then "${dir}/physical.tsv" else "${dir}/combined/physical.tsv");
          configuration = ref artifacts "${dir}/output.frames";
          packingReceipt = ref artifacts "${dir}/packing.tsv";
          parentManifestSha256 = if parent == null then null else hash parent;
          parentImplementationSha256 = if parent == null then null else parent.implementation.sha256;
          parentPrefix = if parent == null then null else parent.prefix;
        };
    in manifest;
  a = make "A" null;
  ab = make "AB" a;
  abc = make "ABC" ab;
  manifests = { A = a; AB = ab; ABC = abc; };
  stages = builtins.mapAttrs (prefix: manifest: {
    inherit manifest;
    manifestSha256 = hash manifest;
    dependencies = lib.optional (manifest.parentPrefix != null) manifest.parentPrefix;
    executor = "local-retained-evidence-replay-v1";
    status = "requires-local-admission";
  }) manifests;
in
assert plans == canonical;
assert plans.ABC.ownership == builtins.fromJSON (builtins.readFile (fixture + "/ownership.example.json"));
assert sourceHashes == inputs;
assert machineHashes == reviewedMachineHashes;
assert decoderLockSha256 == "daa9d4e8f602c760ba509015f7122fc2af1d6643775109c1ce2e22ba79c0eeeb";
assert componentHashes == {
  a = "5860c2fb43e98d930cff60a63f09f991b558eed2a410b54b9ef5603563cf70f9";
  b = "c22babd728e845a453183829e80a304b9beb33d942936cbc2d8689810b5a240a";
  c = "60c17807ad9d4a8722340c9e7e2e53d5bf429355e31fd66e61a2cbbb7061410e";
};
assert builtins.elem backend [ "vivado" "openxc7" ];
if backend == "openxc7" then {
  schema = 1; strategy = "strict-additive-v1"; inherit backend;
  status = "rejected"; reason = guarded.admission; evidence = guarded.frame_audit;
  stages = {}; fallback = null;
} else {
  schema = 1; strategy = "strict-additive-v1"; inherit backend;
  status = "requires-local-admission"; fallback = null;
  execution = "replay-only";
  inherit stages;
}
