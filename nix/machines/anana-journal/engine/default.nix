# Virtual I/O characterization only. Do not route or program.
{
  id = "development/anana-journal-engine";
  board = "basys3";
  backend = "fpgatool-openxc7";
  design = {
    entry = "projects/anana-i/tests/fixtures/journal_boundary.py";
    inputs = import ./_inputs.nix;
  };
  implementation = {
    synthesis = "explicit-registers";
    fixed_elaboration = true;
    bitstream = "anana-journal-engine";
    timing_model = "pinned-default";
    route.seed = 1;
  };
  acceptance = { clocks.board = 100.0; };
}
