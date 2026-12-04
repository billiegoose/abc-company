#!/usr/bin/env bash
# Run in the pinned OpenXC7 shell from a fresh attempt directory.
# Pass the experimental native nextpnr binary and the conventional build directory.
set -euo pipefail
ulimit -c 0
nextpnr=${1:?pass the experimental nextpnr-himbaechel executable}
references=${2:?pass the directory with mapped A, AB and ABC references}
fixture=$(cd -- "$(dirname -- "$0")" && pwd)
chip=${FPGA_TOOL_CHIPDB_DIR:?}/xc7a35tcpg236.bin
constids=${NEXTPNR_XILINX_PYTHON_DIR:?}/himbaechel/uarch/xilinx/constids.inc
db=${PRJXRAY_DB_DIR:?}/artix7
part=xc7a35tcpg236-1
TIMEFORMAT='%R'
(set -o noclobber; printf 'phase\tseconds\texit\n' > costs.tsv)
sha256sum "$nextpnr" "$chip" "$constids" "$references"/{a,ab,abc}/mapped.json > inputs.sha256
measure() {
    local phase=$1 status=0
    shift
    { time "$@" > "$phase.log" 2>&1; } 2> "$phase.seconds" || status=$?
    printf '%s\t%s\t%s\n' "$phase" "$(cat "$phase.seconds")" "$status" >> costs.tsv
    return "$status"
}
route() {
    local stage=$1 input=$2
    shift 2
    timeout -k 5 90 "$nextpnr" --chipdb "$chip" --device xc7a35tcpg236 --seed 1 --freq 100 \
        --json "$input" --write "$stage/routed.json" --report "$stage/timing.json" \
        --detailed-timing-report -o "route-checkpoint=$stage/checkpoint.json" \
        -o "fasm=$stage/routed.fasm" "$@"
}
checkpoint() {
    python3 "$fixture/locked_openxc7.py" "$@" --chipdb "$chip" --constids "$constids"
}
for top in a ab abc; do
    mkdir "full-$top"
    measure "full-$top/route" route "full-$top" "$references/$top/mapped.json" -o "xdc=$references/$top/pins.xdc"
done

mkdir replay
checkpoint continue full-a/checkpoint.json replay/input.json
measure replay/route route replay replay/input.json --no-pack --no-place
checkpoint compare full-a/checkpoint.json replay/checkpoint-diff.json \
    --candidate replay/checkpoint.json --require-preservation
checkpoint compare full-a/routed.json replay/report-diff.json \
    --candidate replay/routed.json --require-preservation
fasm_features() { sed -e '/^[[:space:]]*#/d' -e '/^[[:space:]]*$/d' "$1" | LC_ALL=C sort; }
fasm_features full-a/routed.fasm > replay/expected.fasm
fasm_features replay/routed.fasm > replay/actual.fasm
diff -u replay/expected.fasm replay/actual.fasm > replay/fasm.diff

parent=full-a
for top in ab abc; do
    attempt="add-$top"
    mkdir "$attempt"
    printf '%s\t%s\n' "$top" "$parent" >> parents.tsv
    checkpoint extend "$parent/checkpoint.json" "$attempt/input.json" \
        --candidate "full-$top/checkpoint.json" --layer "${top: -1}"
    measure "$attempt/route" route "$attempt" "$attempt/input.json" --no-pack --no-place
    checkpoint compare "$parent/checkpoint.json" "$attempt/checkpoint-diff.json" \
        --candidate "$attempt/checkpoint.json" --layer "${top: -1}" --require-preservation
    checkpoint compare "$parent/routed.json" "$attempt/report-diff.json" \
        --candidate "$attempt/routed.json" --layer "${top: -1}" --require-preservation
    parent=$attempt
done

for stage in full-a replay add-ab add-abc; do
    measure "$stage/frames" bash -c 'fasm2frames --part "$1" --db-root "$2" "$3/routed.fasm" > "$3/packed.frames"' \
        pack "$part" "$db" "$stage"
    measure "$stage/pack" xc7frames2bit --part_file "$db/$part/part.yaml" --part_name "$part" \
        --frm_file "$stage/packed.frames" --output_file "$stage/output.bit"
    measure "$stage/bitread" bitread -C -part_file "$db/$part/part.yaml" \
        -o "$stage/readback.frames" "$stage/output.bit"
done
cmp full-a/readback.frames replay/readback.frames
python3 "$fixture/audit_openxc7_resume_frames.py" . "$db" > frame-audit.json
