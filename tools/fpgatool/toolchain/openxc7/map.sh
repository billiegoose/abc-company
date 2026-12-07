#!/usr/bin/env bash
set -euo pipefail
stage_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
if [ "${1:-}" = --isolated ]; then
  shift
  exec python3 -I "$stage_dir/stage.py" map "$@"
fi
cd "$1/pipelinec/top"
if [ "${FPGA_STAGE_ISOLATED:-0}" != 1 ]; then
  ghdl_export=$(grep '^export GHDL_PREFIX=' top.sh)
  eval "$ghdl_export"
fi
passes="$stage_dir/transforms.py"
if [ "$#" -eq 2 ] && python3 -c 'import json,sys; sys.exit("pad-bram-data-lanes" not in json.loads(sys.argv[1])["transforms"])' "$2"; then
  python3 "$passes" coarse "$PWD" "$2"
  yosys -Q -T -m "$PYPELINEC_YOSYS_GHDL_PLUGIN" -s fixed-coarse.ys > fixed-coarse.log 2>&1
  yosys -Q -T -p 'read_rtlil fixed-coarse.il; select top; write_json -selected fixed-coarse.json' > fixed-export.log 2>&1
  python3 "$passes" pad "$PWD" "$2"
  yosys -Q -T -s fixed-map.ys > fixed-map.log 2>&1
else
  yosys -Q -T -m "$PYPELINEC_YOSYS_GHDL_PLUGIN" -s top_yosys.ys
fi
if [ "$#" -eq 2 ]; then
  python3 "$passes" post-map "$PWD" "$2"
fi
test -s top.json
