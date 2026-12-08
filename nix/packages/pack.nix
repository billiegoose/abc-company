{ pkgs, mapped, routed, accepted, part, recipeFile, prjxray, python, pythonPath, xray, name ? "blink" }:
let
  inherit (pkgs) lib;
  adapter = import ./openxc7-adapter.nix { stage = "pack"; };
  source = builtins.path { name = "openxc7-pack-publication"; path = ../..; filter = path: type:
    let root = toString ../..; rel = lib.removePrefix (root + "/") (toString path);
        files = [ "nix/packages/pack-bundle.py" "nix/packages/implementation-bundle.py" "tools/fpgatool/toolchain/openxc7/acceptance.py" ];
    in if type == "directory" then toString path == root || builtins.any (f: lib.hasPrefix (rel + "/") f) files else builtins.elem rel files;
  };
  tools = [ prjxray python pkgs.bash pkgs.coreutils ];
  receipt = pkgs.writeText "packing-inputs.json" (builtins.toJSON {
    schema = 1; stage = "pack"; backend = "openxc7"; device = part;
    system = pkgs.stdenv.hostPlatform.system;
    tools = { inherit prjxray python pythonPath xray adapter source recipeFile; };
    options = { qualification = "implementation-only"; };
  });
in pkgs.runCommand "fpga-${name}-bitstream" { nativeBuildInputs = [ python ]; } ''
  python3 -B ${source}/nix/packages/pack-bundle.py prepare ${mapped} ${routed} ${accepted} "$TMPDIR/input" ${lib.escapeShellArg part} ${recipeFile}
  python3 -I ${adapter}/toolchain/openxc7/stage.py pack \
    --scratch "$TMPDIR/scratch" --output "$TMPDIR/native" --input "$TMPDIR/input" \
    --tool-path ${lib.makeBinPath tools} --python-path ${lib.escapeShellArg pythonPath} \
    --constraints ${routed}/pins.xdc --part ${lib.escapeShellArg part} --xray-db ${xray} \
    > "$TMPDIR/pack.log" 2>&1 || { cat "$TMPDIR/pack.log"; exit 1; }
  python3 -B ${source}/nix/packages/pack-bundle.py publish ${mapped} ${routed} ${accepted} "$TMPDIR/native" "$out" ${receipt} "$TMPDIR/pack.log" ${recipeFile}
''
