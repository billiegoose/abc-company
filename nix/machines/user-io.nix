{ lib }:
let
  components = import ../../hardware/components/user-io/components.nix;
  inherit (import ../lib/hardware.nix { inherit lib; }) evalMachine;
  instance = component: { inherit component; view = if component == "buttonInput" then "pypeline" else "rtl"; clocks = builtins.mapAttrs (n: _: n) components.${component}.clocks; };
  endpoint = instance: port: { inherit instance port; };
  link = a: p: b: q: { from = endpoint a p; to = endpoint b q; };
  binding = instance: port: pads: { inherit pads; endpoint = endpoint instance port; mode = "external"; };
  pins = prefix: n: builtins.genList (i: "${prefix}${toString i}") n;
  controls = { left = "BTNL"; right = "BTNR"; up = "BTNU"; down = "BTND"; center = "BTNC"; };
  wiring = {
    board = "basys3";
    backend = "openxc7";
    inherit components;
    instances = { switches = instance "switchInput";
      chaser = instance "demoChaser"; display = instance "sevenSegment"; } // lib.mapAttrs (n: _: instance "buttonInput") controls;
    links = { mask = link "switches" "mask" "chaser" "mask";
      pattern = link "chaser" "pattern" "display" "pattern"; } // lib.mapAttrs (n: _: link n "level" "chaser" n) controls;
    pinBindings = {
      sw = binding "switches" "raw" (pins "SW" 16);
      led = binding "chaser" "leds" (pins "LD" 16);
      an = binding "display" "anodes" (pins "AN" 4);
      seg = binding "display" "segments" [ "CA" "CB" "CC" "CD" "CE" "CF" "CG" "DP" ];
    } // lib.mapAttrs (n: pad: binding (lib.removePrefix "btn_" n) "raw" [ pad ]) (lib.mapAttrs' (n: pad: { name = "btn_${n}"; value = pad; }) controls);
  };
  modules = [ wiring ];
in { inherit modules; plan = evalMachine modules; }
