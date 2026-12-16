# Select only declared regular files, preserving repository-relative paths.
# Never recursively copy a directory into a design input. The root flake's
# Git source also excludes untracked files; this filter works on raw paths too.
{ lib }:
let
  select = { root, files, name ? "fpga-design-source" }:
    let
      valid = path: builtins.isString path && path != "" &&
        builtins.all (part: part != "" && part != "." && part != ".." &&
          !(lib.hasPrefix "." part) && !(builtins.elem part [
            "build" "out" "cache" "__pycache__" "node_modules" "result" "credentials"
          ])) (lib.splitString "/" path);
      included = lib.unique files;
      # Checking each component also prevents traversal through symlinked directories.
      regular = path: let
        walk = dir: parts:
          let head = builtins.head parts; tail = builtins.tail parts;
              kind = (builtins.readDir dir).${head} or null;
          in if tail == [] then kind == "regular"
             else kind == "directory" && walk (dir + "/${head}") tail;
      in walk root (lib.splitString "/" path);
    in assert builtins.all valid included;
       assert builtins.all regular included;
       # The root must be a canonical absolute path (e.g. a flake source).
       # A symlink spelling of the root would not match Nix filter callback paths.
       builtins.path {
         path = root;
         inherit name;
         filter = path: type:
           let relative = lib.removePrefix (toString root + "/") (toString path);
           in toString path == toString root ||
             (type == "directory" && builtins.any (file: lib.hasPrefix (relative + "/") file) included) ||
             (type == "regular" && builtins.elem relative included);
       };
  # The audited file lists deliberately do not discover newly created files.
  # Update them when adding an actual design dependency.
  boardDesignFiles = _root: recipe:
    let board = (import ../boards.nix { inherit lib; }).${recipe.board};
    in recipe.design.inputs ++ [ "tools/fpgatool/${board.backend.constraints}" ];
  boardDesign = root: recipe: select {
    inherit root;
    files = boardDesignFiles root recipe;
  };
  blinkRecipe = import ../targets/examples/blink;
  rasterRecipe = import ../targets/raster-engine/runtime;
  manifests = {
    blink = boardDesignFiles ../.. blinkRecipe;
    raster = boardDesignFiles ../.. rasterRecipe;
    compilerTests = import ../checks/compiler-inputs.nix;
  };
in {
  inherit select manifests boardDesign boardDesignFiles;
  blink = root: boardDesign root blinkRecipe;
  raster = root: boardDesign root rasterRecipe;
  compilerTests = root: select { inherit root; files = manifests.compilerTests; };
}
