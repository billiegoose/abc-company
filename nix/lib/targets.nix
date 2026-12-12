{ lib }:
let
  # Null is module-level absence, never a JSON recipe field. Preserve list order.
  project = value:
    if builtins.isAttrs value then lib.mapAttrs (_: project) (lib.filterAttrs (_: v: v != null) value)
    else if builtins.isList value then map project value
    else if builtins.isString value && builtins.hasContext value then
      throw "FPGA target: projection cannot contain Nix store dependencies"
    else value;
  distinct = values: builtins.length (lib.unique values) == builtins.length values;
  require = condition: message: if condition then true else throw "FPGA target: ${message}";
  evaluate = development: modules:
    let
      cfg = (lib.evalModules { modules = [ ../schemas/target.nix ] ++ modules; }).config;
      data = project cfg;
      board = cfg.kind == "board";
      boardFields = [ cfg.implementation cfg.acceptance cfg.physical ];
      aliases = data.aliases or [];
    in
    assert require (distinct aliases) "duplicate alias in ${cfg.id}";
    assert require (builtins.length (builtins.filter (v: v != null) [ cfg.design.entry cfg.design.prepare cfg.design.machine ]) == 1) "${cfg.id}: exactly one entry, preparation or machine required";
    assert require (cfg.design.machine == null || (board && cfg.backend == "fpgatool-openxc7" && ((cfg.design.machine == "kitchen-sink-bars" && cfg.id == "fpgatool/kitchen-sink-composed") || (cfg.design.machine == "user-io" && cfg.id == "fpgatool/led-chaser")))) "${cfg.id}: unsupported machine target";
    assert require (cfg.design.inputs != []) "${cfg.id}: empty source closure";
    assert require (if board then builtins.all (v: v != null) boardFields else builtins.all (v: v == null) boardFields) "${cfg.id}: incompatible board/simulation fields";
    assert require (board == builtins.elem cfg.backend [ "fpgatool-openxc7" "fpgatool-vivado" ]) "${cfg.id}: incompatible backend";
    assert require (!board || builtins.all (name: builtins.match "[A-Za-z][A-Za-z0-9_-]*" name != null) (builtins.attrNames cfg.acceptance.clocks)) "${cfg.id}: invalid clock role";
    assert require (!board || ((development || cfg.physical.tests != []) && distinct (map (test: test.id) cfg.physical.tests))) "${cfg.id}: empty or duplicate physical tests";
    builtins.deepSeq data data;
  evalTarget = evaluate false;
  evalDevelopment = modules: evaluate true ([ ({ lib, ... }: {
    id = lib.mkDefault "development/experiment";
    kind = lib.mkDefault "board";
    qualification.checks = lib.mkDefault [];
    physical.tests = lib.mkDefault [];
  }) ] ++ modules);
  evalTargets = moduleGroups:
    let
      targets = map evalTarget moduleGroups;
      names = lib.concatMap (target: [ target.id ] ++ (target.aliases or [])) targets;
      registry = builtins.listToAttrs (map (target: { name = target.id; value = target; }) targets);
    in
    assert require (distinct names) "duplicate target ID or alias";
    builtins.deepSeq registry registry;
  resolveTarget = registry: name:
    let matches = builtins.filter (target: target.id == name || builtins.elem name (target.aliases or [])) (builtins.attrValues registry);
    in if builtins.length matches == 1 then builtins.head matches
       else throw "FPGA target: unknown or ambiguous target ${name}";
in { inherit evalTarget evalDevelopment evalTargets resolveTarget; }
