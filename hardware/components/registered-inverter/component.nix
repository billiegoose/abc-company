# Reuse the fixture's registered ABI, not its Verilog implementation.
{ lib }:
let
  fixture = (import ../../../nix/machines/additive-fixture.nix { inherit lib; }).plans.ABC.components.b;
in fixture // {
  identity = { vendor = "anana"; library = "pypeline"; name = "registered-inverter"; version = "1"; };
  views = { pypeline = {
    format = "pipelinec"; top = "registered_inverter";
    sources = map (name: "hardware/components/registered-inverter/${name}") [ "component.py" "entry.py" ];
    backends = [ "openxc7" ]; parameters = {};
  }; };
  qualification = [ "registered-inverter.cycles" ];
}
