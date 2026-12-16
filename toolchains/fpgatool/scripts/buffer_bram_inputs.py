"""Optional XC7 post-map hold repair for direct FF-to-BRAM data paths.

Insert identity LUTs, not pipeline registers. This transformation does not
establish timing closure: the resulting design must still pass routed setup
and hold checks. Preserve the original netlist and audit every insertion.
"""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
from copy import deepcopy


def encode(document):
    return (json.dumps(document, separators=(',', ':')) + '\n').encode()


def buffer_inputs(document, *, include_parity=False):
    original = encode(document)
    result = deepcopy(document)
    module = result['modules']['top']
    cells, nets = module['cells'], module['netnames']
    drivers = defaultdict(list)
    for name, cell in cells.items():
        for port, direction in cell['port_directions'].items():
            if direction == 'output':
                for bit in cell['connections'][port]:
                    if isinstance(bit, int):
                        drivers[bit].append((name, cell['type'], port))
    targets = []
    for name, cell in cells.items():
        if cell['type'] not in ('RAMB18E1', 'RAMB36E1'):
            continue
        ports = ('DIADI', 'DIBDI', 'DIPADIP', 'DIPBDIP') if include_parity else ('DIADI', 'DIBDI')
        for port in ports:
            for index, bit in enumerate(cell['connections'].get(port, [])):
                sources = drivers.get(bit, [])
                if len(sources) == 1 and sources[0][1] in ('FDRE', 'FDSE', 'FDCE', 'FDPE') and sources[0][2] == 'Q':
                    targets.append((name, port, index))
    # Include module ports when allocating new Yosys bit identifiers.
    highest = max((b for bits in [*(bits for c in cells.values() for bits in c['connections'].values()),
                                  *(n['bits'] for n in nets.values()),
                                  *(p['bits'] for p in module.get('ports', {}).values())]
                   for b in bits if isinstance(b, int)), default=1)
    changes = []
    for i, (name, port, index) in enumerate(sorted(targets)):
        cell = cells[name]
        old = cell['connections'][port][index]
        assert isinstance(old, int) and cell['port_directions'][port] == 'input'
        new = highest + i + 1
        lut, net = f'hold_repair_identity_{i}', f'hold_repair_signal_{i}'
        if lut in cells or net in nets:
            raise ValueError('hold-repair identifier already present')
        cell['connections'][port][index] = new
        cells[lut] = dict(hide_name=0, type='LUT1', parameters={'INIT': '10'},
                          attributes={'keep': '1'}, port_directions={'I0': 'input', 'O': 'output'},
                          connections={'I0': [old], 'O': [new]})
        nets[net] = dict(hide_name=0, bits=[new], attributes={})
        changes.append(dict(cell=name, port=port, index=index, original_net=old,
                            repaired_net=new, lut=lut, net=net))
    repaired = encode(result)
    verify_projection(document, result, changes)
    return result, dict(original_sha256=sha256(original).hexdigest(),
                        repaired_sha256=sha256(repaired).hexdigest(),
                        changes=changes, logical_projection_verified=True)


def verify_projection(original, repaired, changes):
    projected = deepcopy(repaired)
    module = projected['modules']['top']
    cells, nets = module['cells'], module['netnames']
    for change in reversed(changes):
        name, port, index = change['cell'], change['port'], change['index']
        old, new = change['original_net'], change['repaired_net']
        lut = cells.pop(change['lut'])
        assert lut['type'] == 'LUT1' and lut['parameters'] == {'INIT': '10'}
        assert lut['connections'] == {'I0': [old], 'O': [new]}
        assert nets.pop(change['net'])['bits'] == [new]
        assert cells[name]['connections'][port][index] == new
        cells[name]['connections'][port][index] = old
    if encode(projected) != encode(original):
        raise ValueError('buffered netlist is not an exact identity projection')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('audit', type=Path)
    parser.add_argument('--include-parity', action='store_true', help='also repair direct register paths into writable packed-memory data lanes')
    args = parser.parse_args()
    paths = {p.resolve() for p in (args.source, args.destination, args.audit)}
    if len(paths) != 3 or args.destination.exists() or args.audit.exists():
        parser.error('require distinct paths and new destination/audit files')
    raw = args.source.read_bytes()
    document = json.loads(raw)
    if raw != encode(document):
        parser.error('expected canonical compact Yosys netlist')
    result, audit = buffer_inputs(document, include_parity=args.include_parity)
    args.destination.write_bytes(encode(result))
    args.audit.write_text(json.dumps(audit, indent=2) + '\n')
    print(f"Inserted {len(audit['changes'])} identity LUTs; exact logical projection verified")


if __name__ == '__main__':
    main()
