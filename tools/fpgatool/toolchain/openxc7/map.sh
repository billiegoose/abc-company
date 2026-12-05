#!/usr/bin/env bash
set -euo pipefail
cd "$1/pipelinec/top"
source <(grep '^export GHDL_PREFIX=' top.sh)
passes=/workspace/toolchain/openxc7/transforms.py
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
