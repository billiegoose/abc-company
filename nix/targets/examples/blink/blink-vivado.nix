let
  base = import ./default.nix;
in base // {
  id = "examples/blink-vivado";
  backend = "fpgatool-vivado";
  implementation = {
    synthesis = "explicit-registers";
    inherit (base.implementation) bitstream;
  };
}
