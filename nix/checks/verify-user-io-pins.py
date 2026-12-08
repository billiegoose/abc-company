"""Check every declared kitchen-sink pad against the unchanged board XDC."""
import json
import re
import sys
from pathlib import Path

plan = json.loads(Path(sys.argv[1]).read_text())
manifest = json.loads(Path(sys.argv[2]).read_text())
xdc = Path(sys.argv[3]).read_text()
loc = dict((port, pad) for pad, port in re.findall(r'^set_property LOC (\S+) \[get_ports (\w+)\]$', xdc, re.M))
standard = dict((port, value) for value, port in re.findall(r'^set_property IOSTANDARD (\S+) \[get_ports (\w+)\]$', xdc, re.M))
for name, pin in plan['platform']['pins'].items():
    ref = 'clk_100p0' if name == 'oscillator' else name
    assert (pin['packagePin'], pin['ioStandard']) == (loc[ref], standard[ref]), name
expected = {'clk': 'oscillator'}
for prefix, pin_prefix, count in [('sw', 'SW', 16), ('led', 'LD', 16), ('an', 'AN', 4)]:
    expected.update({f'{prefix}[{i}]': f'{pin_prefix}{i}' for i in range(count)})
expected.update({f'seg[{i}]': n for i, n in enumerate(('CA','CB','CC','CD','CE','CF','CG','DP'))})
expected.update({f'btn_{name}': 'BTN'+name[0].upper() for name in ('left','right','up','down','center')})
assert {p['port']:p['pad'] for p in manifest['pins']} == expected
assert all(p['packagePin'] == plan['platform']['pins'][p['pad']]['packagePin'] for p in manifest['pins'])
assert manifest['clocks'] == {'sys_clk': {'edge':'rising','port':'clk','rateHz':100000000,'reset':None}}
print(f"PASS: {len(plan['platform']['pins'])} platform pads and {len(expected)} projected user-I/O pads match original XDC")
