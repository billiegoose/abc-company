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
  modules = [ ../hardware/basys3/platform.nix wiring ];
in { inherit modules; plan = evalMachine modules; }
