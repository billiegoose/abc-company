#!/usr/bin/env python3
"""Pad whole-word block memories immediately before XC7 memory mapping.

Run after generic memory optimization, which otherwise removes unused lanes.
Every logical octet occupies eight ordinary data bits followed by a zero.
Preserve logical signals, addresses, enables, clocks and memory semantics.
This deliberately supports only the whole-word, non-wide-port memories used
by the geometry engine. Unsupported configurations fail rather than guess.
"""
import argparse
import copy
import json
from pathlib import Path


def pad_memories(document):
    result = copy.deepcopy(document)
    modules = result['modules']
    if set(modules) != {'top'}:
        raise ValueError('Expected a selected, flattened top-only JSON design')
    top = modules['top']
    bits = [b for net in top.get('netnames', {}).values() for b in net['bits'] if isinstance(b, int)]
    bits += [b for port in top['ports'].values() for b in port['bits'] if isinstance(b, int)]
    bits += [b for cell in top['cells'].values() for port in cell['connections'].values() for b in port if isinstance(b, int)]
    next_bit = max(bits, default=1) + 1
    report = []
    for name, cell in top['cells'].items():
        if cell['type'] != '$mem_v2' or cell.get('attributes', {}).get('ram_style') != 'block':
            continue
        p = cell['parameters']
        c = cell['connections']
        width, size, nr, nw = (int(p[k], 2) for k in ('WIDTH', 'SIZE', 'RD_PORTS', 'WR_PORTS'))
        if not width or not size or nr not in (1, 2) or nw not in (0, 1):
            raise ValueError(f'{name}: unsupported memory shape')
        if any(int(p[k], 2) for k in ('RD_WIDE_CONTINUATION', 'WR_WIDE_CONTINUATION')):
            raise ValueError(f'{name}: wide ports unsupported')
        physical = 9 * ((width + 7) // 8)
        logical_positions = tuple(9 * (i // 8) + i % 8 for i in range(width))
        padding_positions = set(range(physical)) - set(logical_positions)
        def pad(values, words, padding):
            if len(values) != width * words:
                raise ValueError(f'{name}: malformed word vector')
            out = []
            for j in range(words):
                v = [padding(j, k) for k in range(physical)]
                for i, k in enumerate(logical_positions):
                    v[k] = values[j * width + i]
                out.extend(v)
            return out
        def fresh(_j, _k):
            nonlocal next_bit
            b = next_bit
            next_bit += 1
            return b
        # Capture all logical values before modifying the cell.
        original = copy.deepcopy(cell)
        enable = c['WR_EN']
        if nw and (len(enable) != width or any(b != enable[0] for b in enable)):
            raise ValueError(f'{name}: partial-word write enable unsupported')
        c['WR_DATA'] = pad(c['WR_DATA'], nw, lambda j,k: '0')
        c['WR_EN'] = pad(enable, nw, lambda j,k: enable[j * width])
        c['RD_DATA'] = pad(c['RD_DATA'], nr, fresh)
        for key, words in (('INIT', size), ('RD_INIT_VALUE', nr), ('RD_ARST_VALUE', nr), ('RD_SRST_VALUE', nr)):
            p[key] = ''.join(reversed(pad(list(reversed(p[key])), words, lambda j,k: '0')))
        p['WIDTH'] = format(physical, f'0{len(p["WIDTH"])}b')
        # Independently project the padded memory back into its logical shape.
        projected = copy.deepcopy(cell)
        projected['parameters']['WIDTH'] = original['parameters']['WIDTH']
        for key, words in (('WR_DATA', nw), ('WR_EN', nw), ('RD_DATA', nr)):
            v = c[key]
            projected['connections'][key] = [v[j*physical+k] for j in range(words) for k in logical_positions]
        for key, words in (('INIT', size), ('RD_INIT_VALUE', nr), ('RD_ARST_VALUE', nr), ('RD_SRST_VALUE', nr)):
            v = list(reversed(p[key]))
            projected['parameters'][key] = ''.join(reversed([v[j*physical+k] for j in range(words) for k in logical_positions]))
        if projected != original:
            raise ValueError(f'{name}: logical projection changed')
        assert not nw or all(c['WR_DATA'][k] == '0' for k in padding_positions)
        report.append(dict(name=name, logical_width=width, padded_width=physical, size=size, read_ports=nr))
    if not report:
        raise ValueError('No explicitly marked block memories found')
    return result, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    result, report = pad_memories(json.loads(args.source.read_text()))
    args.output.write_text(json.dumps(result, separators=(',', ':')) + '\n')
    args.report.write_text(json.dumps(report, indent=2) + '\n')
    for m in report:
        print(f"{m['logical_width']} -> {m['padded_width']} x {m['size']}: {m['name'].split('.')[-2]}")
    print(f'Padded and verified {len(report)} block memories.')


if __name__ == '__main__':
    main()
