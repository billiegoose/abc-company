# Existing typed composition contract; promotion/extension belongs to the
# composition migration, not the root flake.
{
  target = ./target.nix;
  registeredSampleV1 = ../../tools/fpgatool/experiments/additive/composition/options.nix;
}
