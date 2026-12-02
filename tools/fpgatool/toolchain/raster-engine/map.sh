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
if [ -f "$build/buffer-bram-inputs.json" ]; then
    mv fixed-route-input.json fixed-route-input-unbuffered.json
    repair_options=()
    if [ -f "$build/runtime-font.json" ]; then
        repair_options+=(--include-parity)
    fi
    python3 /workspace/scripts/buffer_bram_inputs.py fixed-route-input-unbuffered.json fixed-route-input.json hold-repair-audit.json "${repair_options[@]}"
    python3 - <<'PY_AUDIT'
import json
from pathlib import Path
p = Path('fixed-pin-audit.json')
audit = json.loads(p.read_text())
repair = json.loads(Path('hold-repair-audit.json').read_text())
assert audit['verified_data_lanes'] and repair['logical_projection_verified']
audit['resources']['luts'] += len(repair['changes'])
audit['hold_repair'] = repair
p.write_text(json.dumps(audit, indent=2) + '\n')
PY_AUDIT
fi
if [ "${3:-}" != "--map-only" ]; then
    bash "$build/route.sh" "$build" "$2"
fi
