#!/usr/bin/env bash
set -euo pipefail
if [[ $# != 1 ]]; then
    echo "Usage: $0 NEW_ATTEMPT_DIRECTORY" >&2
    exit 2
fi
fixture=$(cd -- "$(dirname -- "$0")" && pwd)
mkdir -- "$1"
cd -- "$1"
for top in a ab abc; do
    mkdir "$top"
    (
        cd "$top"
        cp "$fixture/layers.v" .
        cp "$fixture/a.xdc" pins.xdc
        if [[ "$top" != a ]]; then cat "$fixture/b.xdc" >> pins.xdc; fi
        if [[ "$top" == abc ]]; then cat "$fixture/c.xdc" >> pins.xdc; fi
        yosys -Q -l synth.log -p "read_verilog layers.v; synth_xilinx -family xc7 -top $top -flatten; write_json mapped.json"
        nextpnr-xilinx --chipdb "${FPGA_TOOL_CHIPDB_DIR:?}/xc7a35tcpg236.bin" \
            --json mapped.json --xdc pins.xdc --seed 1 --write routed.json \
            --fasm routed.fasm --report timing.json --log route.log
    )
done
