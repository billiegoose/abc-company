# Proprietary stages are deliberately not derivations or substitutable outputs.
{ recipe, privateInputSha256 }:
assert recipe.backend == "fpgatool-vivado";
assert builtins.match "[0-9a-f]{64}" privateInputSha256 != null;
let
  automatic = recipe.implementation.synthesis == "auto-pipelined";
  node = dependencies: { inherit dependencies; executor = "offline-rootless-podman-v1"; };
in {
  schema = 1;
  target = recipe.id;
  backend = recipe.backend;
  system = "x86_64-linux";
  inherit privateInputSha256;
  batchSeconds = if automatic then 1800 else 600;
  recipeSha256 = builtins.hashString "sha256" (builtins.toJSON recipe);
  elaboration = {
    synthesis = recipe.implementation.synthesis;
    compilerBackend = "vivado";
    characterizationBackend = if automatic then "vivado" else null;
    fixedElaboration = !automatic;
    jobs = 1;
  };
  stages = {
    elaborate = node [ "private-input" "pinned-pipelinec" "nix-environment" "source" ];
    map = node [ "elaborate" "private-input" ];
    route = node [ "map" "private-input" ];
    accept = node [ "elaborate" "map" "route" ];
    pack = node [ "route" "accept" "private-input" ];
  };
}
