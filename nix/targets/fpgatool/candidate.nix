{ lib, ... }:
{
  imports = [ ./basys3.nix ];
  class = "candidate";
  qualification.references = lib.mkDefault [ "docs/migrations/fpgatool-basys3-hardware-validation.md" ];
}
