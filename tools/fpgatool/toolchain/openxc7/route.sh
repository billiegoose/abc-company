#!/usr/bin/env bash
set -euo pipefail
cd "$1/pipelinec/top"
nextpnr-xilinx --chipdb "$FPGA_TOOL_CHIPDB_DIR/$3" --xdc "/workspace/$2" \
  --json top.json --pre-pack ../clocks.py --seed "$4" --timing-allow-fail \
  --report timing.json --detailed-timing-report --write routed.json --fasm top.fasm
test -s timing.json && test -s routed.json && test -s top.fasm
