# Exact cycle-level verification of the immutable RTL used by the map stage.
{ pkgs, elaboration, mode }:
let
  verifier = ../../platform/fpgatool/pypeline_parity.py;
  fixture = ../../toolchains/fpgatool/toolchain/tests/pypeline-parity/check.vhd;
in pkgs.runCommand "fpga-${mode}-exact-rtl" { nativeBuildInputs = [ pkgs.python312 pkgs.ghdl ]; } ''
  mkdir "$out"
  python3 -B ${verifier} ${elaboration} ${mode} immutable-openxc7 ${fixture} "$TMPDIR/fixture-ghdl" > "$out/verify-rtl.log" 2>&1 || { cat "$out/verify-rtl.log"; exit 1; }
  printf '%s\n' '${elaboration}' > "$out/elaboration-path.txt"
  sha256sum ${elaboration}/stage-manifest.json | cut -d' ' -f1 > "$out/elaboration-sha256.txt"
  sha256sum ${fixture} | cut -d' ' -f1 > "$out/fixture-sha256.txt"
''
