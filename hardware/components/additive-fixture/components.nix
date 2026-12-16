# The component-only RTL matches the historical experiment exactly. No board pin or
# machine instance is part of these reusable definitions.
let
  register = name: width: { inherit name width; clock = "sys_clk"; initialization = { kind = "power-up"; bits = if width == 3 then "000" else "0"; }; };
  port = direction: register: {
    inherit direction register;
    protocol = "registered-sample-v1";
    width = 1;
    clock = "sys_clk";
    initialization = { kind = "power-up"; bits = "0"; };
  };
  layer = name: registers: ports: qualification: {
    components.${name} = {
      identity = { vendor = "anana"; library = "additive-fixture"; inherit name; version = "1"; };
      views.rtl = {
        top = "layer_${name}";
        format = "verilog";
        sources = [ "hardware/components/additive-fixture/layer_${name}.v" ];
        backends = [ "openxc7" "vivado" ];
      };
      clocks.sys_clk = { rateHz = 100000000; port = "clk"; edge = "rising";
        reset = { kind = "none"; port = null; active = null; release = null; }; };
      inherit registers ports;
      qualification = [ "fixture.rtl" qualification ];
    };
  };
  output = { data_out = port "output" "data_out"; };
  input = { data_in = port "input" "sampled"; };
in {
  a = layer "a" [ (register "count" 3) (register "data_out" 1) ] output "fixture.counter";
  b = layer "b" [ (register "sampled" 1) (register "data_out" 1) ] (input // output) "fixture.ab-handoff";
  c = layer "c" [ (register "sampled" 1) (register "data_out" 1) ] (input // output) "fixture.bc-handoff";
}
