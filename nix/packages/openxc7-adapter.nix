# Only the exact shared scripts needed by this stage enter its source closure.
{ stage }:
let
  root = ../../toolchains/fpgatool;
  files = [ "toolchain/openxc7/stage.py" "toolchain/openxc7/${stage}.sh" ]
    ++ (if stage == "map" then [ "toolchain/openxc7/transforms.py"
      "scripts/pad_bram_data_lanes.py" "scripts/buffer_bram_inputs.py" ] else []);
in builtins.path {
  name = "openxc7-${stage}-adapter";
  path = root;
  filter = path: type:
    let rel = builtins.substring (builtins.stringLength (toString root) + 1) (-1) (toString path);
    in if type == "directory" then path == toString root || builtins.any (f: builtins.substring 0 (builtins.stringLength rel + 1) f == rel + "/") files
       else builtins.elem rel files;
}
