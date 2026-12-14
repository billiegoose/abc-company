#!/usr/bin/env python3
"""Generate compile-time ANANA fault constants from the canonical TSV."""
import argparse
import csv
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent / 'examples' / 'hardware'
TABLE = ROOT / 'error_codes.tsv'
OUTPUT = ROOT / 'error_codes.py'


def render(table=TABLE):
    constants = []
    used = set()
    names = set()
    legacy = set()
    reserved = set()
    subsystem_ids = {}
    subsystem_names = {}
    with table.open(newline='', encoding='utf-8') as handle:
        rows = csv.DictReader(handle, delimiter='\t')
        if rows.fieldnames != ['code', 'subsystem', 'symbol', 'status', 'meaning']:
            raise ValueError('invalid fault registry header')
        for row in rows:
            if None in row or any(v is None for v in row.values()) or not row['meaning']:
                raise ValueError(f'invalid registry row: {row}')
            code, subsystem, symbol, status = (row[k] for k in ('code', 'subsystem', 'symbol', 'status'))
            if not re.fullmatch(r'[0-9A-F]{4}(?:-[0-9A-F]{4})?', code):
                raise ValueError(f'invalid hexadecimal code/range: {code}')
            bounds = [int(x, 16) for x in code.split('-')]
            first, last = bounds[0], bounds[-1]
            if last < first:
                raise ValueError(f'reversed range: {code}')
            if status == 'legacy':
                if symbol:
                    raise ValueError('legacy entries must not generate new constants')
                legacy.update(range(first, last + 1))
                continue
            if status == 'active' or (status == 'reserved' and not symbol):
                high = first >> 8
                if not high or (last >> 8) != high or not (first & 255):
                    raise ValueError(f'invalid subsystem allocation: {code}')
                if (subsystem_ids.setdefault(subsystem, high) != high or
                        subsystem_names.setdefault(high, subsystem) != subsystem):
                    raise ValueError(f'inconsistent subsystem allocation: {code} {subsystem}')
            if status == 'reserved' and not symbol:
                if reserved.intersection(range(first, last + 1)):
                    raise ValueError(f'overlapping reserved range: {code}')
                reserved.update(range(first, last + 1))
                continue
            if not re.fullmatch(r'[A-Z][A-Z0-9_]*', symbol) or symbol in names or first != last or first in used:
                raise ValueError(f'duplicate/invalid constant: {code} {symbol}')
            if status == 'active':
                if not first & 255:
                    raise ValueError(f'reserved low byte: {code}')
            elif not (status == 'reserved' and first == 0 and symbol == 'NO_FAULT'):
                raise ValueError(f'invalid constant status: {row}')
            names.add(symbol)
            used.add(first)
            constants.append((first, symbol))
    if (subsystem_ids.get('QSPI'), subsystem_ids.get('Filesystem'), subsystem_ids.get('JTAG')) != (1, 2, 3):
        raise ValueError('foundation subsystem allocations are fixed at 01, 02, 03')
    if 0 not in used or used & (legacy | reserved) or reserved & legacy:
        raise ValueError('missing zero sentinel or overlapping ANANA/legacy allocation')
    return '# Generated from error_codes.tsv by generate_error_codes.py; do not edit.\n' + ''.join(f'{symbol} = 0x{code:04X}\n' for code, symbol in sorted(constants))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    expected = render()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text() != expected:
            raise SystemExit('error_codes.py is stale; run generate_error_codes.py')
        print('Fault registry and generated constants agree')
    else:
        OUTPUT.write_text(expected)


if __name__ == '__main__':
    main()
