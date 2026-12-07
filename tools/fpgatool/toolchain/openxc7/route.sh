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
  cmp "$db/$part/package_pins.csv" "$db/xc7a50tcpg236-1/package_pins.csv"
  cp "$db/$part/package_pins.csv" package_pins.csv
fi
constraints="${FPGA_STAGE_SOURCE_ROOT:-/workspace}/$2"
[[ "$2" != /* ]] || constraints="$2"
nextpnr-xilinx --chipdb "$FPGA_TOOL_CHIPDB_DIR/$3" --xdc "$constraints" \
  --json top.json --pre-pack ../clocks.py --seed "$4" --timing-allow-fail \
  --report timing.json --detailed-timing-report --write routed.json --fasm top.fasm
test -s timing.json && test -s routed.json && test -s top.fasm
