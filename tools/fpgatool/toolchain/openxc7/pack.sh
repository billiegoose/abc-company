#!/usr/bin/env bash
set -euo pipefail
stage_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
if [ "${1:-}" = --isolated ]; then
  shift
  exec python3 -I "$stage_dir/stage.py" pack "$@"
fi
build="$1"
constraints="${FPGA_STAGE_SOURCE_ROOT:-/workspace}/$2"
[[ "$2" != /* ]] || constraints="$2"
part="$3"
cd "$build/pipelinec/top"
# Preserve the existing Basys 3 QSPI DQ1 pull-up compatibility contract.
python3 - "$constraints" <<'PY'
import json
from pathlib import Path
import sys
if 'set_property PULLUP true [get_ports QspiDQ1]' in Path(sys.argv[1]).read_text():
    top = json.loads(Path('top.json').read_text())['modules']['top']
    if 'QspiDQ1' in top['ports']:
        fasm = Path('top.fasm')
        lines = fasm.read_text().splitlines(keepends=True)
        none = 'LIOB33_X0Y47.IOB_Y1.PULLTYPE.NONE'
        pullup = 'LIOB33_X0Y47.IOB_Y1.PULLTYPE.PULLUP'
        matches = [i for i, line in enumerate(lines) if line.strip() in (none, pullup)]
        if len(matches) != 1:
            raise SystemExit('Expected exactly one Basys 3 QspiDQ1 PULLTYPE feature')
        lines[matches[0]] = pullup + '\n'
        fasm.write_text(''.join(lines))
PY
db="$PRJXRAY_DB_DIR/artix7"
# The Basys 3 database routes through the A50T equivalent package.
if [ "$part" = xc7a35tcpg236-1 ]; then
  python3 - "$db/$part" "$db/xc7a50tcpg236-1" <<'PYTHON'
from pathlib import Path
import sys
left, right = map(Path, sys.argv[1:])
for name, skip in [('package_pins.csv', 0), ('part.yaml', 2)]:
    def content(root):
        with (root/name).open('rb') as stream:
            for _ in range(skip):
                stream.readline()
            return stream.read()
    if content(left) != content(right):
        raise SystemExit(f'Basys 3 database alias mismatch: {name}')
PYTHON
fi
fasm2frames --part "$part" --db-root "$db" top.fasm > top.frames
xc7frames2bit --part_file "$db/$part/part.yaml" --part_name "$part" \
  --frm_file top.frames --output_file top.bit
test -s top.frames && test -s top.bit
