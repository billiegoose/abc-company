# Compose the reviewed subsystem contracts; no cross-domain data links.
{ lib }:
let
  api = import ../lib { inherit lib; };
  user = (import ./user-io.nix { inherit lib; }).plan;
  uart = (import ./uart-echo.nix { inherit lib; }).plan;
  video = (import ./video.nix { inherit lib; }).plans;
  logical = plan: api.generateMachine { inherit plan; top = if plan == user then "user_io" else "machine_top"; componentElaboration = true; };
  userGenerated = logical user;
  uartGenerated = logical uart;
  videoPins = v: [{ port = "clk"; pad = "oscillator"; }] ++
    map (b: { port = b.pad; inherit (b) pad; }) (builtins.attrValues v.external) ++
    lib.concatLists (lib.mapAttrsToList (name: b: lib.imap0 (i: pad: {
      port = "VGA_${lib.toUpper name}" + lib.optionalString (builtins.length b.pads > 1) "[${toString i}]";
      inherit pad;
    }) b.pads) v.vga);
  planFor = variant: let
    v = video.${variant};
    pinRows = lib.unique (map (p: { inherit (p) port pad; }) (userGenerated.manifest.pins ++ uartGenerated.manifest.pins) ++ videoPins v);
    pins = map (p: p // { inherit (v.platform.pins.${p.pad}) packagePin ioStandard direction; }) pinRows;
    instances = { userIo = userGenerated.manifest; uart = uart.instances.uart; echo = uart.instances.echo;
      generator = v.components.generator; mouse = v.components.mouse; };
  in assert user.platform == uart.platform && user.platform.part == v.platform.part && builtins.all (p: user.platform.pins.${p}.packagePin == v.platform.pins.${p}.packagePin && user.platform.pins.${p}.direction == v.platform.pins.${p}.direction && user.platform.pins.${p}.ioStandard == v.platform.pins.${p}.ioStandard) (builtins.attrNames v.platform.pins);
     assert builtins.length pins == 68;
     assert builtins.length (lib.unique (map (p: p.packagePin) pins)) == 68;
     assert builtins.length (lib.unique (map (p: p.port) pins)) == 68;
     { schema = 1; profile = "kitchen-sink-v1"; backend = "openxc7";
       id = "fpgatool/kitchen-sink-composed"; part = v.platform.part;
       inherit variant pins instances;
       platform = v.platform;
       domains = v.domains;
       subsystems = { userIo = userGenerated.manifest; uart = uartGenerated.manifest; video = v; };
       clocks = { clk = 100.0; pixel = 148.5; };
       strategy = "linked"; physicalPreservation = false;
     };
in { plans = { bars = planFor "bars"; black = planFor "black"; }; }
