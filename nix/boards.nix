{ lib }:
let inherit (import ./lib/boards.nix { inherit lib; }) evalBoard;
in {
  basys3 = evalBoard [ ../hardware/boards/basys3/board.nix ];
}
