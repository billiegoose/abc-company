{ lib }:
let inherit (import ./lib/boards.nix { inherit lib; }) evalBoard;
in {
  basys3 = evalBoard [ ./hardware/basys3/board.nix ];
}
