set -euo pipefail
build="$1"
cd "$build/pipelinec/top"
seed="$2"
target=60
netlist=fixed-route-input.json
clocks=../clocks.py
nextpnr-xilinx --chipdb /workspace/build/font-v2-timingdb/xc7a35tcpg236.bin \
  --xdc /workspace/boards/basys3/pins.xdc --json "$netlist" --pre-pack "$clocks" \
  --seed "$seed" --timing-allow-fail --report "fixed-${target}-timing.json" \
  --detailed-timing-report --write "fixed-${target}-routed.json" --fasm "fixed-${target}.fasm" \
  > "fixed-${target}-route.log" 2>&1
python3 - "$target" <<'PY'
from pathlib import Path
import json
import sys
target=sys.argv[1]
timing=json.loads(Path(f'fixed-{target}-timing.json').read_text())
log=Path(f'fixed-{target}-route.log').read_text(errors='replace')
print(json.dumps(timing['fmax'],indent=2))
print('Reported hold/min violations:',log.count('Hold/min time violation'))
for line in log.splitlines():
    if 'Max frequency for clock' in line or 'Hold/min time violation' in line:
        print(line)
PY
