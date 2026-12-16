# Reuse the qualified diagnostic RFV2 patch, never mutate the default database.
{ pkgs, nextpnr, defaultChipdb, model }:
let
  corrected = pkgs.runCommand "fpga-rfv2-corrected-chipdb" {
    nativeBuildInputs = [ pkgs.python312 pkgs.patch ];
  } ''
    mkdir -p "$TMPDIR/inputs/scripts" "$TMPDIR/inputs/toolchain/patches"
    cp ${../../toolchains/fpgatool/scripts/build_font_v2_timing_db.py} "$TMPDIR/inputs/scripts/build_font_v2_timing_db.py"
    cp ${../../toolchains/fpgatool/toolchain/patches/openxc7-font-v2-timing-probe.patch} "$TMPDIR/inputs/toolchain/patches/openxc7-font-v2-timing-probe.patch"
    export PRJXRAY_DB_DIR=${nextpnr}/share/nextpnr/external/prjxray-db
    python3 "$TMPDIR/inputs/scripts/build_font_v2_timing_db.py" --output "$TMPDIR/db"
    mkdir "$out"
    cp "$TMPDIR/db/chipdb-xc7a50t.bin" "$TMPDIR/db/timing-audit.json" "$out/"
    ln -s chipdb-xc7a50t.bin "$out/xc7a35tcpg236.bin"
  '';
in assert builtins.elem model [ "pinned-default" "rfv2-corrected" ]; {
  inherit model;
  chipdb = if model == "pinned-default" then defaultChipdb else corrected;
}
