# Virtual I/O, map-only diagnostic. Never route or program this cut.
{
  id = "development/anana-channels-request";
  board = "basys3";
  backend = "fpgatool-openxc7";
  design = { entry = "projects/anana-i/analysis/channel_request.py"; inputs = import ./_inputs.nix; };
  implementation = {
    synthesis = "explicit-registers";
    fixed_elaboration = true;
    bitstream = "anana-channels-request";
    timing_model = "pinned-default";
    route.seed = 1;
  };
  acceptance.clocks.board = 100.0;
}
