{
  basys3 = ../hardware/basys3/machine.nix;
  board = ./board.nix;
  target = ./target.nix;
  component = ./component.nix;
  machine = ./machine.nix;
  # Historical schema for reproducibility, not the maintained machine API.
  registeredSampleV1 = ../../tools/fpgatool/experiments/additive/composition/options.nix;
}
