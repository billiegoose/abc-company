# Virtual I/O characterization only. Do not route or program.
{
  id = "development/anana-journal-control";
  board = "basys3";
  backend = "fpgatool-openxc7";
  design = {
    entry = "projects/anana-i/analysis/journal_control.py";
    inputs = import ./_inputs.nix;
  };
  implementation = {
    synthesis = "explicit-registers";
    fixed_elaboration = true;
    bitstream = "anana-journal-control";
    timing_model = "pinned-default";
    route.seed = 1;
  };
  acceptance = { clocks.board = 100.0; };
}
