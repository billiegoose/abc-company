# Virtual I/O characterization only. Do not route or program.
{
  id = "development/anana-journal-hash";
  board = "basys3";
  backend = "fpgatool-openxc7";
  design = {
    entry = "projects/anana-i/analysis/journal_hash.py";
    inputs = import ./_inputs.nix;
  };
  implementation = {
    synthesis = "explicit-registers";
    fixed_elaboration = true;
    bitstream = "anana-journal-hash";
    timing_model = "pinned-default";
    route.seed = 1;
  };
  acceptance = { clocks.board = 100.0; };
}
