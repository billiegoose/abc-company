{ pkgs, packages }:
pkgs.runCommand "fpga-video-hdl-check" {
  nativeBuildInputs = [ pkgs.iverilog pkgs.yosys pkgs.python312 ];
} ''
  tests=${./video}
  cells=${pkgs.yosys}/share/yosys/xilinx/cells_sim.v
  for mode in coarse mapped; do
    python3 -B "$tests/fixtures.py" "$mode" ${packages.component--video-bars} ${packages.component--video-black} ${packages.component--mouse-video} fixtures.json cases.vh
    yosys -Q -T -p 'read_json fixtures.json; write_verilog -noattr fixtures.v' > "$mode-fixtures.log"
    for top in test boundaries mouse_test; do
      case "$top" in
        test) bench=pixels ;;
        boundaries) bench=boundaries ;;
        mouse_test) bench=mouse ;;
      esac
      iverilog -g2012 -I "$tests" -I . -s "$top" -o sim "$tests/$bench.v" fixtures.v "$cells"
      vvp sim > "$mode-$top.log" 2>&1 || { cat "$mode-$top.log"; exit 1; }
      cat "$mode-$top.log"
    done
  done
  iverilog -g2012 -DVIDEO_GENERATOR=video_bars -s platform_test -o sim "$tests/platform.v" ${../../hardware/components/video/platform.v} "$cells"
  vvp sim > platform.log 2>&1 || { cat platform.log; exit 1; }
  cat platform.log
  mkdir "$out"; cp coarse-*.log mapped-*.log platform.log "$out/"
''
