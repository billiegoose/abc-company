"""Replay the standard modeled setup/hold check and video pad contract."""
import hashlib
import json
from pathlib import Path
import sys

source, mapped, routed, out = map(Path, sys.argv[1:])
sys.path.insert(0, str(source))
from acceptance import check_route


def load(path):
    return json.loads(path.read_text())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


plan = load(mapped / 'integration.json')
route_manifest = load(routed / 'stage-manifest.json')
assert route_manifest['inputs']['upstream'] == {
    'storePath': str(mapped), 'manifestSha256': sha(mapped / 'stage-manifest.json')}
for name in ('pins.xdc', 'clocks.py', 'clocks.json'):
    assert sha(mapped / name) == sha(routed / name), name
report = load(routed / 'reports/timing.json')
assert set(report['fmax']) == {'pixel'}
assert abs(report['fmax']['pixel']['constraint'] - plan['pixel']['rateHz'] / 1e6) < 0.002
netlist = load(routed / 'routed.json')
audit = check_route(report, (routed / 'reports/route.log').read_text(), netlist)
assert audit['hold_violations'] == 0
expected = {'clk': 'oscillator', **{v['pad']: v['pad'] for v in plan['external'].values()}}
for name, v in plan['vga'].items():
    expected.update({'VGA_' + name.upper() + (f'[{i}]' if len(v['pads']) > 1 else ''): p for i, p in enumerate(v['pads'])})
top = netlist['modules']['top']
pads = {n: c for n, c in top['cells'].items() if c['type'] == 'PAD'}
assert pads.keys() == expected.keys()
for name, pad in expected.items():
    spec = plan['platform']['pins'][pad]
    assert pads[name]['attributes']['LOC'] == spec['packagePin']
    assert pads[name]['attributes']['IOSTANDARD'] == spec['ioStandard']
assert len({c['attributes']['NEXTPNR_BEL'] for c in pads.values()}) == len(pads)
result = {'schema': 1, 'status': 'passed-modeled-timing', 'physicalQualification': False,
          'clocks': report['fmax'], 'audit': audit, 'mapped': str(mapped), 'routed': str(routed),
          'routeManifestSha256': sha(routed / 'stage-manifest.json'),
          'pins': {n: plan['platform']['pins'][p]['packagePin'] for n,p in expected.items()}}
out.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
