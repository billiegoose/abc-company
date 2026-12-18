#!/usr/bin/env python3
"""Validate the subsystem registry and generate hardware/host compatibility views."""
import argparse
import csv
import io
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / 'anana_i/subsystems.json'
ABI = ROOT / 'abi/v2/abi.json'
HEADER = '# Generated from subsystems.json by generate_error_codes.py; do not edit.\n'
FIELDS = ['code', 'subsystem', 'symbol', 'status', 'meaning']


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate(registry):
    require(registry['schema_version'] == 1, 'invalid registry version')
    owners, ids, symbols, abi_names = {}, set(), set(), set()
    for row in registry['subsystems']:
        require(re.fullmatch(r'[0-9A-F]{2}', row['id']), 'invalid subsystem ID')
        number = int(row['id'], 16)
        require(number and number not in ids, 'duplicate/zero subsystem ID')
        require(row['name'] and row['name'] not in owners, 'duplicate subsystem name')
        require(re.fullmatch(r'[A-Z][A-Z0-9_]*', row['symbol']) and row['symbol'] not in symbols,
                'duplicate/invalid subsystem symbol')
        require(row['abi_name'] and row['abi_name'] not in abi_names, 'duplicate ABI name')
        require(type(row['diagnostics']) is bool, 'invalid diagnostic allocation')
        owners[row['name']] = row
        ids.add(number); symbols.add(row['symbol']); abi_names.add(row['abi_name'])
    require([owners.get(name, {}).get('id') for name in ('QSPI', 'Filesystem', 'JTAG')]
            == ['01', '02', '03'], 'foundation allocations are fixed at 01/02/03')
    active, reserved, legacy, constants, names = set(), set(), set(), [], set()
    for row in registry['codes']:
        require(set(row) == set(FIELDS) and all(type(v) is str for v in row.values())
                and row['meaning'], 'invalid registry row')
        code, owner, symbol, status, _ = (row[k] for k in FIELDS)
        require(re.fullmatch(r'[0-9A-F]{4}(?:-[0-9A-F]{4})?', code), 'invalid code/range')
        bounds = [int(x, 16) for x in code.split('-')]
        first, last = bounds[0], bounds[-1]
        require(first <= last, 'reversed range')
        values = set(range(first, last + 1))
        if status == 'legacy':
            require(not symbol and first > 0, 'invalid legacy entry')
            legacy |= values  # Contextual overlaps are intentional, including 600D.
            continue
        if symbol == 'NO_FAULT':
            require(code == '0000' and owner == 'None' and status == 'reserved',
                    'NO_FAULT must be 0000')
        else:
            require(owner in owners and owners[owner]['diagnostics'], 'unknown diagnostic owner')
            high = int(owners[owner]['id'], 16)
            require(first >> 8 == last >> 8 == high and first & 255,
                    'invalid subsystem range or reserved zero low byte')
            require(status in ('active', 'reserved'), 'invalid code status')
        if status == 'reserved' and not symbol:
            require(not values & reserved, 'overlapping reserved ranges')
            reserved |= values
            continue
        require(first == last and '-' not in code and re.fullmatch(r'[A-Z][A-Z0-9_]*', symbol)
                and symbol not in names and first not in active, 'duplicate/invalid active constant')
        require(status == 'active' or symbol == 'NO_FAULT', 'invalid constant status')
        names.add(symbol); active.add(first); constants.append((first, symbol))
    require('NO_FAULT' in names and 0 in active, 'missing NO_FAULT')
    require(not (active & reserved or active & legacy or reserved & legacy),
            'active/reserved/legacy collision')
    require(all(not any(value >> 8 == number for value in legacy) for number in ids),
            'subsystem ID overlaps audited legacy diagnostics')
    return sorted(constants)


def render(registry, abi):
    constants = validate(registry)
    subsystems = sorted(registry['subsystems'], key=lambda row: row['id'])
    addresses = {row['abi_name']: [int(row['id'], 16)] for row in subsystems}
    require(addresses == abi['addresses'], 'subsystem addresses disagree with ABI v2')
    diagnostics = {f'{code:04X}': name for code, name in constants if code >> 8 in (4, 5)}
    require(diagnostics == abi['diagnostics'], 'diagnostics disagree with ABI v2')
    errors = HEADER + ''.join(f'{name} = 0x{code:04X}\n' for code, name in constants)
    hardware = HEADER + '# Logical top-level components; no physical port count is implied.\n'
    hardware += ''.join(f"SUBSYSTEM_{row['symbol']} = 0x{row['id']}\n" for row in subsystems)
    host = HEADER + 'SUBSYSTEMS = ' + repr({r['name']: int(r['id'], 16) for r in subsystems}) + '\n'
    host += 'ADDRESSES = {\n' + ''.join(
        f"    {r['abi_name']!r}: {bytes([1, int(r['id'], 16), 0, 0, 0, 0, 0, 0])!r},\n"
        for r in subsystems) + '}\n'
    host += 'DIAGNOSTICS = {\n' + ''.join(f'    {name!r}: 0x{code:04X},\n' for code, name in constants) + '}\n'
    legacy = [row for row in registry['codes'] if row['status'] == 'legacy']
    host += 'LEGACY_RANGES = [\n' + ''.join(f'    {row!r},\n' for row in legacy) + ']\n'
    table = io.StringIO(newline='')
    writer = csv.DictWriter(table, fieldnames=FIELDS, delimiter='\t', lineterminator='\n')
    writer.writeheader(); writer.writerows(registry['codes'])
    return {'error_codes.py': errors, 'subsystem_ids.py': hardware,
            'host_constants.py': host, 'error_codes.tsv': table.getvalue()}


def generate(registry=REGISTRY, output=ROOT / 'anana_i', abi=ABI, *, check=False):
    expected = render(json.loads(Path(registry).read_text()), json.loads(Path(abi).read_text()))
    for name, content in expected.items():
        path = Path(output) / name
        if check:
            require(path.is_file() and path.read_bytes() == content.encode('utf-8'),
                    f'{name} is stale; run generate_error_codes.py')
        else:
            path.write_text(content, encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    try:
        generate(check=args.check)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f'{error}\n')
    print('Subsystem registry, ABI v2 and generated hardware/host constants agree')


if __name__ == '__main__':
    main()
