# Virtual I/O characterization only. Do not route or program.
{
  id = "development/anana-journal-storage-compact";
  board = "basys3";
  backend = "fpgatool-openxc7";
  design = {
    entry = "projects/anana-i/analysis/journal_storage_compact.py";
    inputs = import ./_inputs.nix;
  };
  implementation = {
    synthesis = "explicit-registers";
    fixed_elaboration = true;
    bitstream = "anana-journal-storage-compact";
    timing_model = "pinned-default";
    route.seed = 1;
  };
  acceptance = { clocks.board = 100.0; };
}
