# Independent full-event component; the level-only machine consumes this logic.
let
  reg = name: width: {
    inherit name width; clock = "sys_clk";
    initialization = { kind = "power-up"; bits = builtins.concatStringsSep "" (builtins.genList (_: "0") width); };
  };
  port = direction: protocol: r: {
    inherit direction protocol; inherit (r) width clock initialization;
    register = r.name;
  };
  meta = reg "sync_meta" 1;
  stable = reg "stable" 1;
  pressed = reg "pressed_event" 1;
  released = reg "released_event" 1;
  repeat = reg "repeat_event" 1;
in {
  identity = { vendor = "anana"; library = "button"; name = "button-events"; version = "1"; };
  kind = "integration"; integration = [ "external" "cdc" ]; clockInteraction = null;
  clocks.sys_clk = { rateHz = 100000000; port = "clk"; edge = "rising";
    reset = { kind = "none"; port = null; active = null; release = null; }; };
  ports = {
    raw = port "input" "async-pin-v1" meta;
    level = port "output" "registered-vector-v1" stable;
    pressed = port "output" "registered-vector-v1" pressed;
    released = port "output" "registered-vector-v1" released;
    repeat = port "output" "registered-vector-v1" repeat;
  };
  registers = [ meta (reg "sync_value" 1) stable (reg "count" 21)
    (reg "repeat_count" 26) (reg "repeating" 1) pressed released repeat ];
  views.pypeline = { top = "button_events"; format = "pipelinec"; backends = [ "openxc7" ]; parameters = {};
    sources = map (p: "tools/fpgatool/examples/${p}") [ "hardware/__init__.py" "hardware/buttons.py" "button_component.py" ]; };
  qualification = [ "button.events.cycles" ];
}
