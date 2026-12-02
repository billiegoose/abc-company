#!/usr/bin/env bash
set -euo pipefail
cd "$1/pipelinec/top"
# The pinned compiler supplies the same board-facing Yosys script used in its
# normal final implementation. No raster mapping or BRAM transformation here.
source <(grep '^export GHDL_PREFIX=' top.sh)
yosys -Q -T -m "$PYPELINEC_YOSYS_GHDL_PLUGIN" -s top_yosys.ys
test -s top.json
