let
  sourcePort = { register = "data_out"; direction = "output"; };
  sinkPort = { register = "sampled"; direction = "input"; };
  layer = name: ports: registers: check: {
    components.${name} = {
      identity = { vendor = "anana"; library = "additive-fixture"; inherit name; version = "1"; };
      instance = "u_${name}";
      view = { top = "layer_${name}"; sources = [ "layers.v" ]; constraintFile = "${name}.xdc"; };
      inherit registers;
      clocks.sys_clk = { rateHz = 100000000; port = "clk"; };
      ports = builtins.mapAttrs (_: mapping: mapping // {
        protocol = "registered-sample-v1";
        width = 1;
        clock = "sys_clk";
      }) ports;
    };
    qualification = [ "fixture.rtl" check ];
  };
  platform = {
    platform = {
      part = "xc7a35tcpg236-1";
      clockRatesHz.sys_clk = 100000000;
      clockPad = "oscillator";
      pins = { oscillator = "W5"; led0 = "U16"; led1 = "E19"; led2 = "U19"; };
    };
    qualification = [ "fixture.route" "fixture.timing" ];
  };
  a = layer "a" { data_out = sourcePort; } [ "count[2:0]" "data_out" ] "fixture.counter";
  b = layer "b" { data_in = sinkPort; data_out = sourcePort; } [ "sampled" "data_out" ] "fixture.ab-handoff";
  c = layer "c" { data_in = sinkPort; data_out = sourcePort; } [ "sampled" "data_out" ] "fixture.bc-handoff";

  machineA = {
    pinBindings.a = {
      clk = { pad = "oscillator"; port = "clk"; };
      a_out = { pad = "led0"; port = "data_out"; };
    };
  };
  machineB = {
    pinBindings.b.b_out = { pad = "led1"; port = "data_out"; };
    links.AB = { from = { layer = "a"; port = "data_out"; }; to = { layer = "b"; port = "data_in"; }; };
  };
  machineC = {
    pinBindings.c.c_out = { pad = "led2"; port = "data_out"; };
    links.BC = { from = { layer = "b"; port = "data_out"; }; to = { layer = "c"; port = "data_in"; }; };
  };
in {
  A.imports = [ platform a machineA { order = [ "a" ]; } ];
  AB.imports = [ platform a b machineA machineB { order = [ "a" "b" ]; } ];
  ABC.imports = [ platform a b c machineA machineB machineC { order = [ "a" "b" "c" ]; } ];
}
