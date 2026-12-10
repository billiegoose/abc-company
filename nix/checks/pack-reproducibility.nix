# Both pack builders consume exactly the same accepted route. The distinct
# derivation names force independent packing, not an upstream rebuild.
{ pkgs, packages }:
let
  first = packages.fpgatool--blink--bitstream;
  second = first.overrideAttrs (old: { name = old.name + "-independent-pack"; });
in assert first.drvPath != second.drvPath;
   pkgs.runCommand "openxc7-pack-reproducibility-check" {
     nativeBuildInputs = [ pkgs.python312 ];
     passthru = { inherit first second; };
   } ''
     python3 -B ${./compare-pack-rebuild.py} "$out" ${first} ${second}
   ''
