{ lib }:
let
  inherit (import ../lib/hardware.nix { inherit lib; }) evalMachine;
  components = import ../../hardware/components/additive-fixture/components.nix;
  platform = {
    backend = "openxc7";
    platform = {
      part = "xc7a35tcpg236-1";
      pins = builtins.mapAttrs (_: packagePin: { inherit packagePin; ioStandard = "LVCMOS33"; }) {
        oscillator = "W5"; led0 = "U16"; led1 = "E19"; led2 = "U19";
      };
    };
    domains.sys_clk = { rateHz = 100000000; edge = "rising"; reset = null; };
    clockPins.sys_clk = { pad = "oscillator"; port = "clk"; };
    qualification = [ "fixture.route" "fixture.timing" ];
  };
  instance = name: pad: {
    instances."u_${name}" = { component = name; view = "rtl"; clocks.sys_clk = "sys_clk"; };
    pinBindings."${name}_out" = {
      endpoint = { instance = "u_${name}"; port = "data_out"; };
      pads = [ pad ]; mode = "observation";
    };
  };
  link = from: to: { from = { instance = "u_${from}"; port = "data_out"; }; to = { instance = "u_${to}"; port = "data_in"; }; };
  a = [ platform components.a (instance "a" "led0") ];
  ab = a ++ [ components.b (instance "b" "led1") { links.AB = link "a" "b"; } ];
  abc = ab ++ [ components.c (instance "c" "led2") { links.BC = link "b" "c"; } ];
  modules = { A = a; AB = ab; ABC = abc; };
  orders = { A = [ "a" ]; AB = [ "a" "b" ]; ABC = [ "a" "b" "c" ]; };
  # Version 1 ownership is specific to the historical sequential fixture.
  # It is NOT a generic projection of arbitrary machines or physical evidence.
  resolve = prefix: definitions:
    let plan = evalMachine definitions;
        order = orders.${prefix};
    in plan // { inherit order; ownership = import ./additive-ownership.nix { inherit lib plan order; }; };
in { inherit modules; plans = builtins.mapAttrs resolve modules; }
