{ pkgs, mapped, part, router, python, xray, timingDatabase, chipdbName, seed, pinAudit ? false, timingRipup ? false, timingWeight ? null }:
let
  inherit (pkgs) lib;
  adapter = import ./openxc7-adapter.nix { stage = "route"; };
  bridge = ./implementation-bundle.py;
  tools = [ router python pkgs.bash pkgs.coreutils ];
  receipt = pkgs.writeText "routing-inputs.json" (builtins.toJSON {
    schema = 1; stage = "route"; backend = "openxc7";
    system = pkgs.stdenv.hostPlatform.system; device = part;
    options = { inherit seed pinAudit; timingModel = timingDatabase.model; }
      // lib.optionalAttrs timingRipup { inherit timingRipup; }
      // lib.optionalAttrs (timingWeight != null) { inherit timingWeight; };
    tools = { inherit router python adapter bridge xray chipdbName; chipdb = timingDatabase.chipdb; };
  });
in assert builtins.isInt seed && seed >= 1 && seed <= 2147483647;
   assert builtins.elem timingDatabase.model [ "pinned-default" "rfv2-corrected" ];
   assert builtins.isBool pinAudit && builtins.isBool timingRipup;
   assert timingWeight == null || (builtins.isInt timingWeight && timingWeight >= 1 && timingWeight <= 2147483647);
   pkgs.runCommand "fpga-route-openxc7" {
     nativeBuildInputs = [ python ];
     passthru = { inherit timingDatabase; };
   } ''
     ${python}/bin/python3 -I ${bridge} prepare route ${mapped} "$TMPDIR/input" ${lib.escapeShellArg part}
     ${python}/bin/python3 -I ${adapter}/toolchain/openxc7/stage.py route \
       --scratch "$TMPDIR/scratch" --output "$TMPDIR/native" --input "$TMPDIR/input" \
       --tool-path ${lib.makeBinPath tools} --constraints ${mapped}/pins.xdc \
       --part ${lib.escapeShellArg part} --chipdb ${timingDatabase.chipdb}/${chipdbName} \
       --xray-db ${xray} --seed ${toString seed} ${lib.optionalString pinAudit "--pin-audit"} \
       ${lib.optionalString timingRipup "--timing-ripup"} ${lib.optionalString (timingWeight != null) "--timing-weight ${toString timingWeight}"}
     ${python}/bin/python3 -I ${bridge} publish route ${mapped} "$TMPDIR/native" "$out" ${receipt} "$TMPDIR/native/route.log"
   ''
