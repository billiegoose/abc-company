#!/usr/bin/env bash
# Run in the pinned OpenXC7 shell, from a fresh attempt directory.
set -euo pipefail
ulimit -c 0
fixture=$(cd -- "$(dirname -- "$0")" && pwd)
chip=${FPGA_TOOL_CHIPDB_DIR:?}/xc7a35tcpg236.bin
constids=${NEXTPNR_XILINX_PYTHON_DIR:?}/himbaechel/uarch/xilinx/constids.inc
db=${PRJXRAY_DB_DIR:?}/artix7
part=xc7a35tcpg236-1
TIMEFORMAT='%R'
(set -o noclobber; printf 'phase\tseconds\texit\n' > costs.tsv)
measure() {
    local phase=$1 status=0
    shift
    { time "$@" > "$phase.log" 2>&1; } 2> "$phase.seconds" || status=$?
    printf '%s\t%s\t%s\n' "$phase" "$(cat "$phase.seconds")" "$status" >> costs.tsv
    return "$status"
}
route() { nextpnr-xilinx --chipdb "$chip" "$@"; }
restore() { python3 "$fixture/locked_openxc7.py" "$@" --chipdb "$chip" --constids "$constids"; }
sha256sum "$chip" "$constids" > database.sha256
command -v nextpnr-xilinx > tools.txt
yosys -V >> tools.txt
route --version >> tools.txt 2>&1
for top in a ab abc; do
    mkdir "$top"
    cp "$fixture/a.xdc" "$top/pins.xdc"
    if [[ "$top" != a ]]; then cat "$fixture/b.xdc" >> "$top/pins.xdc"; fi
    if [[ "$top" == abc ]]; then cat "$fixture/c.xdc" >> "$top/pins.xdc"; fi
    measure "$top/synth" yosys -Q -p "read_verilog $fixture/layers.v; synth_xilinx -family xc7 -top $top -flatten; write_json $top/mapped.json"
    measure "$top/route" route --json "$top/mapped.json" --xdc "$top/pins.xdc" --seed 1 \
        --write "$top/routed.json" --fasm "$top/routed.fasm" --report "$top/timing.json" --detailed-timing-report
    measure "$top/frames" bash -c 'fasm2frames --part "$1" --db-root "$2" "$3/routed.fasm" > "$3/reference.frames"' \
        pack "$part" "$db" "$top"
    measure "$top/bitstream" xc7frames2bit --part_file "$db/$part/part.yaml" --part_name "$part" \
        --frm_file "$top/reference.frames" --output_file "$top/reference.bit"
done
measure raw-reopen route --json a/routed.json --no-pack --no-place --no-route --write raw-reopen.json || :
measure restore-names restore reopen a/routed.json replay-input.json
if measure reopen route --json replay-input.json --no-pack --no-place --no-route --write replay-output.json; then
    python3 "$fixture/locked_openxc7.py" compare replay-input.json replay-diff.json --candidate replay-output.json
fi

measure continuation-input restore continue a/routed.json continuation-input.json
measure continuation route --json continuation-input.json --xdc a/pins.xdc --seed 1 \
    --no-pack --no-place --write continuation.json || :

parent=a
for top in ab abc; do
    mkdir "locked-$top"
    attempt=locked-$top
    if measure "$attempt/splice" restore extend "$parent/routed.json" "$attempt/input.json" \
        --candidate "$top/routed.json" --layer "${top: -1}"; then
        if measure "$attempt/route" route --json "$attempt/input.json" --xdc "$top/pins.xdc" --seed 1 \
            --no-pack --no-place --write "$attempt/routed.json" --fasm "$attempt/routed.fasm" \
            --report "$attempt/timing.json" --detailed-timing-report; then
            python3 "$fixture/locked_openxc7.py" compare "$parent/routed.json" "$attempt/diff.json" \
                --candidate "$attempt/routed.json"
        fi
    fi
    # Keep the second transition independent of any failed first transition.
    # The TSV identifies the actual input used by each diagnostic.
    printf '%s\t%s\n' "$top" "$parent" >> parents.tsv
    if [[ -s "$attempt/routed.json" ]]; then parent=$attempt; else parent=$top; fi
done

mkdir root-control
measure root-control/splice restore extend a/routed.json root-control/input.json \
    --candidate ab/routed.json --layer b --omit-clock-root
if measure root-control/route route --json root-control/input.json --xdc ab/pins.xdc --seed 1 \
    --no-pack --no-place --write root-control/routed.json --fasm root-control/routed.fasm \
    --report root-control/timing.json --detailed-timing-report; then
    python3 "$fixture/locked_openxc7.py" compare a/routed.json root-control/diff.json \
        --candidate root-control/routed.json
fi
