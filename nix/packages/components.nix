{ pkgs, packages }:
let
  inherit (pkgs) lib;
  fixture = (import ../machines/additive-fixture.nix { inherit lib; }).plans.ABC.components;
  inverter = import ../../hardware/components/registered-inverter/component.nix { inherit lib; };
  uart = (import ../machines/uart-echo.nix { inherit lib; }).plan.components;
  build = component: viewName: lib.makeOverridable (import ./component.nix) {
    inherit pkgs packages component viewName;
    backend = "openxc7"; part = "xc7a35tcpg236-1";
  };
in {
  component--button = build (import ../../hardware/components/user-io/button-component.nix) "pypeline";
  component--uart = build uart.uart "pypeline";
  component--uart-echo-policy = build uart.echo "pypeline";
  component--fixture-a = build fixture.a "rtl";
  component--fixture-b = build fixture.b "rtl";
  component--fixture-c = build fixture.c "rtl";
  component--registered-inverter = build inverter "pypeline";
}
