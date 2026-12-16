# Explicit integration protocols deliberately do not impersonate the strict
# registered sample/vector ABI. The subsystem is the synthesis boundary.
let
  init = bits: { kind = "power-up"; inherit bits; };
  unspecified = { kind = "unspecified"; bits = null; };
  reg = name: width: bits: { inherit name width; clock = "sys_clk"; initialization = init bits; };
  zeros = n: builtins.concatStringsSep "" (builtins.genList (_: "0") n);
  port = direction: width: protocol: clock: {
    inherit direction width protocol clock; register = null; initialization = unspecified;
  };
  input = port "input";
  output = port "output";
  clock = { rateHz = 100000000; port = "clk"; edge = "rising";
    reset = { kind = "none"; port = null; active = null; release = null; }; };
  component = name: top: file: clocks: ports: registers: integration: {
    identity = { vendor = "anana"; library = "user-io"; inherit name; version = "1"; };
    kind = "integration";
    inherit clocks ports registers integration;
    views.rtl = { inherit top; format = "verilog"; sources = [ "hardware/components/user-io/${file}.v" ]; backends = [ "openxc7" ]; };
    qualification = [ "user-io.${name}.cycles" ];
  };
  sys = { sys_clk = clock; };
  comb = { kind = "combinational"; cycles = 0; };
in {
  switchInput = (component "switch-input" "switch_input" "switch_input" {} {
    raw = input 16 "async-pin-v1" null;
    mask = output 16 "switch-mask-v1" null;
  } [] [ "external" "protocol" ]) // { latency.mask = comb; };
  buttonInput = let button = import ./button-component.nix; in button // {
    identity = { vendor = "anana"; library = "user-io"; name = "button-input"; version = "2"; };
    # The existing subsystem consumes a level, not a capture-register ABI.
    # Its generated implementation is still checked against the full button contract.
    ports = button.ports // { level = output 1 "debounced-level-v1" "sys_clk"; };
    latency = {
      level = { kind = "conditional"; cycles = 2000002; };
      pressed = { kind = "conditional"; cycles = 2000002; };
      released = { kind = "conditional"; cycles = 2000002; };
      repeat = { kind = "conditional"; cycles = 2000002; };
    };
  };
  demoChaser = (component "demo-chaser" "demo_chaser" "chaser" sys {
    mask = input 16 "switch-mask-v1" null;
    left = input 1 "debounced-level-v1" "sys_clk";
    right = input 1 "debounced-level-v1" "sys_clk";
    up = input 1 "debounced-level-v1" "sys_clk";
    down = input 1 "debounced-level-v1" "sys_clk";
    center = input 1 "debounced-level-v1" "sys_clk";
    leds = output 16 "active-high-led-v1" null;
    pattern = output 32 "display-pattern-v1" null;
  } [ (reg "direction" 1 "1") (reg "position" 5 "00000") (reg "count" 25 (zeros 25)) ] [ "external" "protocol" ]) // { latency = { leds = comb; pattern = comb; }; };
  sevenSegment = (component "seven-segment" "seven_segment" "seven_segment" sys {
    pattern = input 32 "display-pattern-v1" null;
    anodes = output 4 "active-low-digit-v1" null;
    segments = output 8 "active-low-segment-v1" null;
  } [ (reg "count" 15 (zeros 15)) (reg "digit" 2 "00") ] [ "external" "protocol" ]) // { latency = { anodes = comb; segments = comb; }; };
}
