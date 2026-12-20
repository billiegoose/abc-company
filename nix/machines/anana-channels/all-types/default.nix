# Virtual I/O, map-only diagnostic. Never route or program this cut.
{
  id = "development/anana-channels-all-types";
  board = "basys3";
  backend = "fpgatool-openxc7";
  design = { entry = "projects/anana-i/tests/fixtures/refined_channel_boundary.py"; inputs = import ./_inputs.nix; };
  implementation = {
    synthesis = "explicit-registers";
    fixed_elaboration = true;
    bitstream = "anana-channels-all-types";
    timing_model = "pinned-default";
    route.seed = 1;
  };
  acceptance.clocks.board = 100.0;
}
