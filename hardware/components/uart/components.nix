# Board-independent 100 MHz, 115200 baud, 8-N-1 transport and optional echo.
let
  zero = n: builtins.concatStringsSep "" (builtins.genList (_: "0") n);
  init = bits: { kind = "power-up"; inherit bits; };
  reg = name: width: bits: { inherit name width; clock = "sys_clk"; initialization = init bits; };
  zreg = name: width: reg name width (zero width);
  port = direction: register: {
    inherit direction; inherit (register) width clock initialization;
    register = register.name; protocol = "registered-vector-v1";
  };
  r = zreg "sampled_request" 16;
  received = zreg "received" 16;
  accepted = zreg "accepted" 8;
  tx = reg "tx_line" 1 "1";
  meta = reg "meta" 1 "1";
  sync = reg "sync" 1 "1";
  echoRx = zreg "sampled_received" 16;
  echoAck = zreg "sampled_accepted" 8;
  echoTx = zreg "request" 16;
  base = name: top: files: ports: registers: {
    identity = { vendor = "anana"; library = "uart"; inherit name; version = "1"; };
    views.pypeline = { inherit top; format = "pipelinec"; backends = [ "openxc7" ];
      sources = map (file: "tools/fpgatool/examples/${file}") files; };
    clocks.sys_clk = { rateHz = 100000000; port = "clk"; edge = "rising";
      reset = { kind = "none"; port = null; active = null; release = null; }; };
    inherit ports registers;
    qualification = [ "uart-echo-native" "uart.${name}.hdl" ];
  };
in {
  uart = (base "uart-115200" "uart_transport" [ "hardware/__init__.py" "hardware/uart_rx.py" "hardware/uart_tx.py" "hardware/uart_transport.py" "uart_transport_component.py" ] {
    rx = (port "input" meta) // { protocol = "async-pin-v1"; };
    tx = port "output" tx;
    request = port "input" r;
    received = port "output" received;
    accepted = port "output" accepted;
  } [ r received accepted tx meta sync (zreg "state" 2) (zreg "timer" 16) (zreg "bit" 3) (zreg "shift" 8)
      (zreg "tx_state" 2) (zreg "tx_timer" 16) (zreg "tx_bit" 3) (zreg "tx_shift" 8) ]) // {
    kind = "integration"; integration = [ "external" "cdc" ];
  };
  echo = base "echo-policy" "uart_echo_policy" [ "hardware/__init__.py" "hardware/uart_echo_policy.py" "uart_echo_component.py" ] {
    received = port "input" echoRx;
    accepted = port "input" echoAck;
    request = port "output" echoTx;
  } [ echoRx echoAck echoTx ];
}
