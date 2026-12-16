{
  board = ./board.nix;
  target = ./target.nix;
  component = ./component.nix;
  machine = ./machine.nix;
  # Historical schema for reproducibility, not the maintained machine API.
  registeredSampleV1 = ../../platform/fpgatool/experiments/additive/composition/options.nix;
}
