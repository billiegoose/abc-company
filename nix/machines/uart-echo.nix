{ lib }:
let
  components = import ../hardware/uart/components.nix;
  inherit (import ../lib { inherit lib; }) evalMachine;
  endpoint = instance: port: { inherit instance port; };
  link = a: p: b: q: { from = endpoint a p; to = endpoint b q; };
  wiring = {
    backend = "openxc7";
    inherit components;
    instances = lib.mapAttrs (component: _: { inherit component; view = "pypeline"; clocks.sys_clk = "sys_clk"; }) components;
    links = {
      received = link "uart" "received" "echo" "received";
      accepted = link "uart" "accepted" "echo" "accepted";
      request = link "echo" "request" "uart" "request";
    };
    pinBindings = {
      RsRx = { endpoint = endpoint "uart" "rx"; pads = [ "RsRx" ]; mode = "external"; };
      RsTx = { endpoint = endpoint "uart" "tx"; pads = [ "RsTx" ]; mode = "external"; };
    };
    qualification = [ "uart.echo-bytes" ];
  };
  # Use the common platform once #69 lands; this minimal projection owns only
  # the UART demo's three pins. No physical operation is implied.
  platform = {
    platform = { part = "xc7a35tcpg236-1"; pins = lib.mapAttrs (_: packagePin: { inherit packagePin; ioStandard = "LVCMOS33"; }) { oscillator = "W5"; RsRx = "B18"; RsTx = "A18"; }; };
    domains.sys_clk = { rateHz = 100000000; edge = "rising"; reset = null; };
    clockPins.sys_clk = { pad = "oscillator"; port = "clk"; };
  };
  modules = [ platform wiring ];
in { inherit modules; plan = evalMachine modules; }
