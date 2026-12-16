# Closed, versioned video integration profile. Unlike the generic v2 machine
# linker, this profile explicitly describes generated clocks and split inout IO.
{ lib }:
let
  t = import ../schemas/hardware-types.nix { inherit lib; };
  inherit (t) types required fields;
  definitions = import ../../hardware/components/video/components.nix;
  boards = import ../boards.nix { inherit lib; };
  generation = (import ../../hardware/boards/basys3/clock-generation.nix).generated.pixel;
  endpoint = instance: port: { inherit instance port; };
  fieldsToLink = [ "x" "y" "active" "r" "g" "b" "hs" "vs" ];
  authored = generator: {
    components = { generator = definitions.${generator}; mouse = definitions.mouse; };
    inherit generator;
    board = "basys3";
    backend = "openxc7";
    pixel = { owner = "platform"; source = generation.source; inherit (generation) rateHz stages lockRelease; };
    lockBehavior = "pause-state-release-ps2-v1";
    instances = { generator = { component = "generator"; domain = "pixel"; }; mouse = { component = "mouse"; domain = "pixel"; }; };
    links = builtins.listToAttrs (map (p: { name = p; value = { from = endpoint "generator" p; to = endpoint "mouse" p; }; }) fieldsToLink);
    external = {
      ps2Clock = { pad = "PS2Clk"; sample = endpoint "mouse" "ps2_clk"; release = endpoint "mouse" "clk_release"; };
      ps2Data = { pad = "PS2Data"; sample = endpoint "mouse" "ps2_data"; release = endpoint "mouse" "data_release"; };
    };
    vga = builtins.listToAttrs (map (p: { name = p; value = {
      from = endpoint "mouse" "out_${p}";
      pads = if p == "hs" then [ "VGA_HS" ] else if p == "vs" then [ "VGA_VS" ] else builtins.genList (i: "VGA_${lib.toUpper p}${toString i}") 4;
    }; }) [ "r" "g" "b" "hs" "vs" ]);
  };
  schema = { ... }: {
    imports = [ ../schemas/component.nix ];
    options = {
      board = required (types.enum (builtins.attrNames boards));
      generator = required (types.enum [ "bars" "black" ]);
      backend = required t.backend;
      pixel = required (fields { owner = t.name; source = t.name; rateHz = t.positive;
        stages = types.listOf (fields { multiply = t.positive; inputDivide = t.positive; outputDivide = t.positive; outputHz = t.positive; });
        lockRelease = fields { asynchronousAssert = types.bool; synchronousReleaseEdges = t.positive; }; });
      lockBehavior = required t.text;
      instances = required (types.attrsOf (fields { component = t.name; domain = t.name; }));
      links = required (types.attrsOf (fields { from = t.endpoint; to = t.endpoint; }));
      external = required (types.attrsOf (fields { pad = t.name; sample = t.endpoint; release = t.endpoint; }));
      vga = required (types.attrsOf (fields { from = t.endpoint; pads = types.listOf t.name; }));
    };
  };
  resolve = modules: (lib.evalModules { modules = [ schema ] ++ modules; }).config;
  require = ok: message: if ok then true else throw "FPGA video v1: ${message}";
  evalVideo = modules: let
    cfg = resolve modules;
    expected = resolve [ (authored cfg.generator) ];
    platform = ((import ../lib/boards.nix { inherit lib; }).machineBoard boards.${cfg.board}).platform;
    plan = (removeAttrs cfg [ "board" ]) // { version = 1; profile = "video-1080p-v1"; inherit platform;
      domains = { sys_clk = { rateHz = 100000000; owner = "platform-oscillator"; }; pixel = { rateHz = 148500000; owner = "platform-mmcm-chain"; }; };
      cdc = { lock = "asynchronous-assert-two-edge-release"; ps2 = "two-stage-synchronizers-in-mouse"; pixelData = "none-single-domain"; };
      timing = { width = 1920; height = 1080; totalWidth = 2200; totalHeight = 1125; pixelHz = 148500000; };
      alignment = { generatorCycles = 1; overlayCycles = 3; unit = "enabled-pixel-edge"; };
    };
  in assert require (cfg.board == expected.board) "unsupported video board";
     assert require (cfg.backend == expected.backend) "unsupported backend";
     assert require (cfg.pixel == expected.pixel && cfg.lockBehavior == expected.lockBehavior) "unsupported clock generation or lock contract";
     assert require (cfg.instances == expected.instances) "unsupported domain or instance binding (no direct CDC)";
     assert require (cfg.components == expected.components) "incompatible versioned component interface, clock, view, or latency";
     assert require (cfg.links == expected.links) "incompatible pixel interface or connection";
     assert require (cfg.external == expected.external && cfg.vga == expected.vga) "invalid physical pin or open-drain ownership";
     builtins.deepSeq plan plan;
in { inherit authored evalVideo; plans = { bars = evalVideo [ (authored "bars") ]; black = evalVideo [ (authored "black") ]; }; }
