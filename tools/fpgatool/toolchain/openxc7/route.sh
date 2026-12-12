#!/usr/bin/env bash
set -euo pipefail
stage_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
if [ "${1:-}" = --isolated ]; then
  shift
  exec python3 -I "$stage_dir/stage.py" route "$@"
fi
cd "$1/pipelinec/top"
if [ "$#" -eq 5 ]; then
  part="$5"
  db="$PRJXRAY_DB_DIR/artix7"
  # The generic Basys 3 chipdb uses the matching A50T pad sites.
  python3 - "$db/$part/package_pins.csv" "$db/xc7a50tcpg236-1/package_pins.csv" <<'PYCOMPARE'
from pathlib import Path
import sys
if Path(sys.argv[1]).read_bytes() != Path(sys.argv[2]).read_bytes():
    raise SystemExit("package pin databases differ")
PYCOMPARE
  cp "$db/$part/package_pins.csv" package_pins.csv
fi
constraints="${FPGA_STAGE_SOURCE_ROOT:-/workspace}/$2"
[[ "$2" != /* ]] || constraints="$2"
route_options=()
if [[ ${FPGA_STAGE_ISOLATED:-0} == 1 ]]; then
  if [[ ${FPGA_ROUTE_TIMING_RIPUP:-0} == 1 ]]; then route_options+=(--tmg-ripup); fi
  if [[ -n ${FPGA_ROUTE_TIMING_WEIGHT:-} ]]; then route_options+=(--placer-heap-timingweight "$FPGA_ROUTE_TIMING_WEIGHT"); fi
fi
nextpnr-xilinx --chipdb "$FPGA_TOOL_CHIPDB_DIR/$3" --xdc "$constraints" \
  --json top.json --pre-pack ../clocks.py --seed "$4" --timing-allow-fail \
  --report timing.json --detailed-timing-report --write routed.json --fasm top.fasm "${route_options[@]}"
test -s timing.json && test -s routed.json && test -s top.fasm
