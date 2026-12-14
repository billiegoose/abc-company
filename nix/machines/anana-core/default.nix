# Draft standalone foundation. Use the existing typed development graph; do
# not register an unqualified machine as a maintained production target.
{
  id = "development/anana-core";
  board = "basys3";
  backend = "fpgatool-openxc7";
  design = {
    entry = "projects/anana-i/anana_core.py";
    inputs = import ./_inputs.nix;
  };
  implementation = {
    synthesis = "explicit-registers";
    bitstream = "anana-core";
    timing_model = "pinned-default";
    route.seed = 1;
  };
  acceptance = {
    clocks.board = 100.0;
    checks = [ "flash-pins" ];
  };
}
