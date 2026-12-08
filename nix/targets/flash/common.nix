{ lib, ... }:
{
  kind = "board";
  class = "candidate";
  board = "basys3";
  backend = "fpgatool-openxc7";
  implementation = {
    timing_model = "pinned-default";
    synthesis = "explicit-registers";
    route.seed = lib.mkDefault 1;
  };
  acceptance = {
    clocks.board = 100.0;
    checks = [ "flash-pins" ];
  };
  qualification.references = [ "tools/fpgatool/docs/flash-qualification.md" ];
}
