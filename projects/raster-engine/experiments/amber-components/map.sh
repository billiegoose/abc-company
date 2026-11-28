set -euo pipefail
build="$1"
cd "$build/pipelinec/top"
python3 "$build/prepare_mapping.py" coarse
source <(grep '^export GHDL_PREFIX=' top.sh)
yosys -Q -T -m "$PYPELINEC_YOSYS_GHDL_PLUGIN" -s fixed-coarse.ys > fixed-coarse.log 2>&1
yosys -Q -T -p 'read_rtlil fixed-coarse.il; select top; write_json -selected fixed-coarse.json' > fixed-export.log 2>&1
python3 "$build/prepare_mapping.py" pad
yosys -Q -T -s fixed-map.ys > fixed-map.log 2>&1
python3 "$build/prepare_mapping.py" audit
bash "$build/route.sh" "$build" "$2"
