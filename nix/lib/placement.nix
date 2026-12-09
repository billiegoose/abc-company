{ lib }:
let
  distinct = xs: builtins.length xs == builtins.length (lib.unique xs);
  require = ok: msg: if ok then true else throw "FPGA placement: ${msg}";
  check = lib.all (x: x);
  validate = platform: local: roleClass: name: group:
    let
      inherit (group) kind footprint coordinateSystem offsets region sites members;
      grid = if footprint != null then footprint.coordinateSystem else coordinateSystem;
      classes = map roleClass members;
      gridClasses = if grid == null then [] else (platform.coordinateSystems.${grid} or (throw "FPGA placement: unknown coordinate system ${grid}")).resourceClasses;
      count = builtins.length members;
    in check [
      (require (members != [] && distinct members) "${name}: empty or duplicate roles")
      (require (lib.all (c: builtins.elem c gridClasses) classes || (kind == "fixed" && grid == null)) "${name}: unsupported resource class")
      (require (if kind == "proximity" then footprint != null && coordinateSystem == null && offsets == [] && region == null && sites == []
        else if kind == "relative" then footprint == null && coordinateSystem != null && builtins.length offsets == count && region == null && sites == []
        else if kind == "region" then !local && footprint == null && coordinateSystem != null && offsets == [] && region != null && region.minX <= region.maxX && region.minY <= region.maxY && sites == []
        else !local && footprint == null && coordinateSystem == null && offsets == [] && region == null && builtins.length sites == count && distinct sites) "${name}: incompatible placement fields")
      (require (builtins.deepSeq classes true) "${name}: unresolved roles")
    ];
in { inherit validate; }
