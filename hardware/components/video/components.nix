# Integration protocols are distinct from the strict registered-vector ABI.
let
  clock = { rateHz = 148500000; port = "clk"; edge = "rising";
    reset = { kind = "none"; port = null; active = null; release = null; }; };
  port = direction: width: protocol: domain: {
    inherit direction width protocol; clock = domain; register = null;
    initialization = { kind = "unspecified"; bits = null; };
  };
  pixel = direction: width: protocol: port direction width protocol "pixel";
  sample = direction: builtins.mapAttrs (name: width: pixel direction width "video-1080p-${name}-v1") {
    x = 12; y = 12; active = 1; r = 4; g = 4; b = 4; hs = 1; vs = 1;
  };
  enable = pixel "input" 1 "pixel-lock-ready-v1";
  rgb = builtins.listToAttrs (map (name: { name = "out_${name}"; value = pixel "output" (if builtins.elem name [ "hs" "vs" ] then 1 else 4) "vga-rgb444-${name}-v1"; }) [ "r" "g" "b" "hs" "vs" ]);
  base = name: files: ports: capabilities: cycles: outputs: {
    identity = { vendor = "anana"; library = "video"; inherit name; version = "1"; };
    kind = "integration"; integration = capabilities; clocks.pixel = clock;
    inherit ports;
    # Integration-profile state is not the exhaustive strict linker register ABI.
    registers = [];
    views.pypeline = { top = builtins.replaceStrings [ "-" ] [ "_" ] name; format = "pipelinec"; backends = [ "openxc7" ];
      sources = map (file: "tools/fpgatool/examples/${file}") ([ "hardware/__init__.py" ] ++ files); };
    latency = builtins.listToAttrs (map (name: { inherit name; value = { kind = "registered"; inherit cycles; }; }) outputs);
    qualification = [ "video.${name}.hdl" "video.${name}.native" ];
  };
  generator = name: content: entry: base name ([ "hardware/video_1080p.py" ] ++ content ++ [ entry ])
    ((sample "output") // { inherit enable; }) [ "protocol" ] 1 (builtins.attrNames (sample "output"));
in {
  bars = generator "video-bars" [ "hardware/vga_test_bars.py" ] "video_bars_component.py";
  black = generator "video-black" [] "video_black_component.py";
  mouse = base "mouse-video" [ "hardware/ps2_mouse.py" "hardware/mouse_cursor.py" "hardware/mouse_video_1080p.py" "mouse_video_component.py" ]
    ((sample "input") // rgb // {
      inherit enable;
      ps2_clk = port "input" 1 "ps2-open-drain-sample-v1" null;
      ps2_data = port "input" 1 "ps2-open-drain-sample-v1" null;
      clk_release = pixel "output" 1 "ps2-open-drain-release-v1";
      data_release = pixel "output" 1 "ps2-open-drain-release-v1";
    }) [ "protocol" "cdc" "external" ] 3 (builtins.attrNames rgb);
}
