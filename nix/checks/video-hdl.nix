{ pkgs, packages }:
pkgs.runCommand "fpga-video-hdl-check" {
  nativeBuildInputs = [ pkgs.iverilog pkgs.yosys ];
} ''
  for mode in coarse mapped; do
    for spec in video-bars:video_bars video-black:video_black mouse-video:mouse_video; do
      name="''${spec%:*}"; top="''${spec#*:}"
      case "$name" in
        video-bars) input=${packages.component--video-bars} ;;
        video-black) input=${packages.component--video-black} ;;
        mouse-video) input=${packages.component--mouse-video} ;;
      esac
      # Remove unused public diagnostic aliases from the simulation copy only.
      yosys -Q -T -p "read_json $input/$mode.json; select -module $top; rename -hide; clean -purge; write_verilog -selected -noattr $name-$mode.v" > "$name-$mode.log"
    done
    iverilog -g2012 -s test -o sim ${./video/pixels.v} video-bars-$mode.v video-black-$mode.v mouse-video-$mode.v ${pkgs.yosys}/share/yosys/xilinx/cells_sim.v
    vvp sim > "$mode.log" 2>&1 || { cat "$mode.log"; exit 1; }
  done
  mkdir "$out"; cp coarse.log mapped.log "$out/"
''
