#!/usr/bin/env python3
"""Audit mapped journal memory lanes and analyzer evidence; never runs a build.

Works on a manifest-bound OpenXC7 map and its fpga analyze JSON. Rankings
are structural, not STA. This is diagnostic evidence, not implementation
acceptance. In particular, connected output bits need not all be live data.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit(mapped, report):
    manifest_path = mapped / 'stage-manifest.json'
    manifest = json.loads(manifest_path.read_text())
    if (manifest['stage'], manifest['status'], manifest['device']) != ('map', 'succeeded', 'xc7a35tcpg236-1'):
        raise ValueError('expected successful Basys 3 map manifest')
    artifacts = {}
    for artifact in manifest['artifacts']:
        path = (mapped / artifact['path']).resolve()
        if not path.is_relative_to(mapped.resolve()) or path.stat().st_size != artifact['bytes'] or sha(path) != artifact['sha256']:
            raise ValueError(f'manifest artifact mismatch: {artifact["path"]}')
        artifacts[artifact['path']] = artifact['sha256']
    analysis = json.loads(report.read_text())
    if analysis['input_sha256'] != artifacts['netlist.json']:
        raise ValueError('analyzer input does not match map manifest')
    cells = json.loads((mapped / 'netlist.json').read_text())['modules']['top']['cells']
    counts = Counter(c['type'] for c in cells.values())
    sinks = Counter(bit for c in cells.values() for port, bits in c['connections'].items()
                    if c.get('port_directions', {}).get(port) == 'input'
                    for bit in bits if isinstance(bit, int))
    modes = {}
    for name, cell in cells.items():
        kind = cell['type']
        if kind not in ('RAMB18E1', 'RAMB36E1'):
            continue
        parameters = {k: v if k.startswith(('RAM_MODE', 'WRITE_MODE')) else int(v, 2)
                      for k, v in cell['parameters'].items()
                      if k.startswith(('RAM_MODE', 'WRITE_MODE_', 'READ_WIDTH_', 'WRITE_WIDTH_', 'DOA_REG', 'DOB_REG'))}
        key = json.dumps([kind, parameters], sort_keys=True)
        group = modes.setdefault(key, dict(primitive=kind, parameters=parameters, count=0, ports={}, instances=[]))
        group['count'] += 1
        group['instances'].append(name)
        for port, bits in cell['connections'].items():
            if port.startswith(('DI', 'DO', 'ADDR', 'CLK', 'WE', 'EN')):
                stats = group['ports'].setdefault(port, dict(total=0, signal_bits=0, constants=Counter(), output_bits_with_cell_sinks=0))
                stats['total'] += len(bits)
                stats['signal_bits'] += sum(isinstance(b, int) for b in bits)
                stats['constants'].update(str(b) for b in bits if not isinstance(b, int))
                if cell['port_directions'][port] == 'output':
                    stats['output_bits_with_cell_sinks'] += sum(isinstance(b, int) and bool(sinks[b]) for b in bits)
    metrics = {}
    for metric, groups in analysis['rankings'].items():
        metrics[metric] = []
        for group in groups:
            top = group['top'][0]
            row = dict(clock=group['clock'], maximum=top[metric], endpoint=top['signal'], cell=top['cell'], port=top['port'])
            if metric == 'depth':
                witness = top['depth_witness']
                row.update(witness_primitives=dict(Counter(w['primitive'] for w in witness)), witness_start=witness[0]['signal'], witness_end=witness[-1]['signal'])
            metrics[metric].append(row)
    return dict(schema=1, scope='mapped diagnostic, not STA or physical qualification',
                manifest_sha256=sha(manifest_path), artifacts=artifacts,
                analysis_sha256=sha(report), input_sha256=analysis['input_sha256'],
                tools=manifest['tools'], options=manifest['options'], inputs=manifest['inputs'],
                cell_types=dict(counts), lut_primitives=sum(counts[f'LUT{i}'] for i in range(1, 7)),
                ff_primitives=sum(counts[k] for k in ('FDRE', 'FDSE', 'FDCE', 'FDPE')),
                bram18_equivalent=counts['RAMB18E1']+2*counts['RAMB36E1'],
                bram_modes=list(modes.values()),
                distributed_ram_instances={kind: [name for name, c in cells.items() if c['type']==kind]
                                          for kind in sorted(counts) if kind.startswith('RAM') and not kind.startswith('RAMB')},
                undriven_bits=analysis['undriven_bits'], undriven_examples=analysis['undriven_examples'],
                rankings=metrics)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('map', type=Path)
    parser.add_argument('analysis', type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.map, args.analysis), indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
