set -euo pipefail
build="$1"
cd "$build/pipelinec/top"
mode=60
part=xc7a35tcpg236-1
python3 - "$mode" <<'PY'
from pathlib import Path
import json
import sys
mode=sys.argv[1]
expected={'60':148.5,'30':74.25}[mode]
d=json.loads(Path(f'fixed-{mode}-timing.json').read_text())
if not {'clk_74p25', 'clk_148p5'}.issubset(d['fmax']) or any(abs(d['fmax'][n]['constraint']-f) >= 0.002 for n,f in [('clk_74p25',74.25),('clk_148p5',expected)]):
    raise SystemExit('Routed report lacks the required pixel clock constraint')
for name,clock in d['fmax'].items():
    if clock['achieved'] < clock['constraint']:
        raise SystemExit(f'Failed setup constraint: {name}')
log=Path(f'fixed-{mode}-route.log').read_text()
if 'Hold/min time violation' in log:
    raise SystemExit('Routed hold timing failed')
audit=json.loads(Path('fixed-pin-audit.json').read_text())
assert audit['verified_data_lanes']
if Path('../../buffer-bram-inputs.json').is_file():
    from hashlib import sha256
    repair = json.loads(Path('hold-repair-audit.json').read_text())
    assert audit['hold_repair'] == repair and repair['logical_projection_verified']
    assert sha256(Path('fixed-route-input-unbuffered.json').read_bytes()).hexdigest() == repair['original_sha256']
    assert sha256(Path('fixed-route-input.json').read_bytes()).hexdigest() == repair['repaired_sha256']
    cells = json.loads(Path(f'fixed-{mode}-routed.json').read_text())['modules']['top']['cells']
    for change in repair['changes']:
        cell = cells[change['lut']]
        assert cell['parameters']['INIT'] == '10'
        assert cell['attributes']['X_ORIG_TYPE'] == 'LUT1'

resources=audit['resources']
assert resources['luts']<=20800 and resources['flip_flops']<=41600
assert resources['ramb36']*2+resources['ramb18']<=100
PY
db="$PRJXRAY_DB_DIR/artix7"
test "$(sha256sum < "$db/xc7a35tcpg236-1/package_pins.csv")" = "$(sha256sum < "$db/xc7a50tcpg236-1/package_pins.csv")"
test "$(tail -n +3 "$db/xc7a35tcpg236-1/part.yaml" | sha256sum)" = "$(tail -n +3 "$db/xc7a50tcpg236-1/part.yaml" | sha256sum)"
fasm2frames --part "$part" --db-root "$db" "fixed-${mode}.fasm" > "fixed-${mode}.frames"
bit="$build/$2.bit"
xc7frames2bit --part_file "$db/$part/part.yaml" --part_name "$part" \
  --frm_file "fixed-${mode}.frames" --output_file "$bit"
python3 - "$bit" <<'PY'
from pathlib import Path
from hashlib import sha256
import struct
import sys
path=Path(sys.argv[1])
data=path.read_bytes()
assert b'xc7a35tcpg236-1' in data[:512]
payload=data[data.index(bytes.fromhex('aa995566')):]
assert struct.pack('>II',0x30018001,0x0362D093) in payload
print(f'{path.name}: {len(data):,} bytes, correct XC7A35T IDCODE, SHA-256 {sha256(data).hexdigest()}')
PY
