"""Audit the OOC user-I/O integration boundary (not a route/qualification)."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

manifest, netlist, receipt = map(Path, sys.argv[1:])
m = json.loads(manifest.read_text())
module = json.loads(netlist.read_text())['modules'][m['top']]
assert {n: {'direction': p['direction'], 'width': len(p['bits'])}
        for n, p in module['ports'].items()} == m['topPorts']
clock = module['ports']['clk']['bits']
assert len(clock) == 1 and type(clock[0]) is int
cells = module['cells']
counts = Counter(c['type'] for c in cells.values())
assert set(counts) <= {'FDRE', 'FDSE', 'INV', 'CARRY4', 'MUXF7', 'MUXF8',
                       *(f'LUT{i}' for i in range(1, 7))}, counts
ffs = [c for c in cells.values() if c['type'] in ('FDRE', 'FDSE')]
assert ffs and all(c['connections']['C'] == clock and c['parameters']['INIT'] in ('0', '1')
                   for c in ffs)
# Independently prove the raw button pad cannot bypass the synchronizer.
for button in ('center', 'down', 'left', 'right', 'up'):
    raw = module['ports'][f'btn_{button}']['bits']
    meta = module['netnames'][f'{button}.meta']['bits']
    sample = module['netnames'][f'{button}.sampled']['bits']
    for source, dest in ((raw, meta), (meta, sample)):
        sinks = [(c, p) for c in cells.values() for p, bits in c['connections'].items()
                 if c['port_directions'][p] == 'input' and set(source) & set(bits)]
        assert len(sinks) == 1, (button, source, len(sinks))
        cell, pin = sinks[0]
        assert pin == 'D' and cell['type'] == 'FDRE' and cell['connections']['Q'] == dest
        assert cell['parameters']['INIT'] == '0'
        assert cell['connections']['CE'] == ['1'] and cell['connections']['R'] == ['0']
    assert module['netnames'][f'{button}.meta']['attributes'].get('ASYNC_REG') == 'TRUE'
    assert module['netnames'][f'{button}.sampled']['attributes'].get('ASYNC_REG') == 'TRUE'
assert sum(counts[f'LUT{i}'] for i in range(1, 7)) < 20800 and len(ffs) < 41600
result = {'schema': 1, 'strategy': 'user-io-out-of-context', 'physicalQualification': False,
          'part': m['part'], 'clockHz': 100000000, 'resources': dict(counts),
          'integrationSha256': hashlib.sha256(manifest.read_bytes()).hexdigest(),
          'netlistSha256': hashlib.sha256(netlist.read_bytes()).hexdigest()}
receipt.write_text(json.dumps(result, sort_keys=True, indent=2) + '\n')
print(result)
