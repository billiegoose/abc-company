{ lib, ... }:
{
  kind = "board";
  board = "basys3";
  acceptance.clocks.board = lib.mkDefault 100.0;
}
