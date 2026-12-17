"""Advisory structural analysis of flat, pre-placement Xilinx 7-series Yosys JSON.

No routed data, timing report, placement, or device delay model enters ranking.
A conservative graph of primitive dependencies is not static timing analysis.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sys
from time import perf_counter


class AnalysisError(ValueError):
    pass


def integer_bits(bits):
    return [b for b in bits if type(b) is int]


def digest(path):
    with Path(path).open('rb') as f:
        return sha256_file(f)


def sha256_file(f):
    h = sha256()
    for block in iter(lambda: f.read(1024 * 1024), b''):
        h.update(block)
    return h.hexdigest()


def load_netlist(path, module='top'):
    with Path(path).open() as f:
        data = json.load(f)
    creator = data.get('creator', '')
    if not isinstance(creator, str) or not (creator.startswith('Yosys ') or creator == 'ANANA conventional component linker v1'):
        raise AnalysisError('expected a pre-placement Yosys or ANANA linked JSON netlist')
    if module not in data.get('modules', {}):
        raise AnalysisError(f'module not found: {module}')
    top = data['modules'][module]
    if not isinstance(top.get('cells'), dict):
        raise AnalysisError('missing mapped cells')
    return top


FF = {'FDRE', 'FDSE', 'FDCE', 'FDPE', 'FDRSE', 'FDCPE', 'FDRE_1', 'FDSE_1', 'FDCE_1', 'FDPE_1'}
LUT = {f'LUT{i}' for i in range(1, 7)} | {'LUT6_2'}
BRAM = {'RAMB18E1', 'RAMB36E1'}
DIST = {'RAM32M', 'RAM64M', 'RAM32X1S', 'RAM64X1S', 'RAM128X1S', 'RAM256X1S', 'RAM32X1D', 'RAM64X1D'}
SRL = {'SRL16', 'SRL16E', 'SRLC16', 'SRLC16E', 'SRLC32E'}
INFRA = {'BUFG', 'BUFGCTRL', 'BUFGCE', 'BUFGMUX', 'BUFH', 'BUFHCE', 'BUFR', 'MMCME2_ADV', 'MMCME2_BASE', 'PLLE2_ADV', 'PLLE2_BASE', 'BSCANE2', 'STARTUPE2', 'GND', 'VCC'}
IO = {'IBUF', 'OBUF', 'IOBUF', 'OBUFT'}
COMB = LUT | {'CARRY4', 'MUXF7', 'MUXF8', 'INV'}


def clock_port(kind, port):
    if kind in FF:
        return 'C' if port != 'C' else None
    if kind in BRAM:
        if port in ('CLKARDCLK', 'CLKBWRCLK'):
            return None
        if port in ('ADDRARDADDR', 'DIADI', 'DIPADIP', 'ENARDEN', 'REGCEAREGCE', 'RSTRAMARSTRAM', 'RSTREGARSTREG', 'WEA'):
            return 'CLKARDCLK'
        if port in ('ADDRBWRADDR', 'DIBDI', 'DIPBDIP', 'ENBWREN', 'REGCEB', 'RSTRAMB', 'RSTREGB', 'WEBWE'):
            return 'CLKBWRCLK'
    if kind in DIST:
        if kind in ('RAM32M', 'RAM64M'):
            return 'WCLK' if port in ('ADDRD', 'WE', 'DIA', 'DIB', 'DIC', 'DID') else None
        return 'WCLK' if port == 'D' or port == 'WE' or re.fullmatch(r'A\d*', port) else None
    if kind in SRL:
        return 'CLK' if port in ('D', 'CE') else None
    return None


def dependencies(kind, output, index, inputs):
    """Return structural input dependencies of an output, not sensitized arcs."""
    if kind in LUT:
        ports = [p for p in inputs if not (kind == 'LUT6_2' and output == 'O5' and p == 'I5')]
        return [b for p in ports for b in inputs[p]]
    if kind == 'CARRY4':
        # O[i] depends on the previous carry and S[i]; CO[i] also uses DI[i].
        return inputs.get('CI', []) + inputs.get('CYINIT', []) + inputs.get('S', [])[:index+1] + inputs.get('DI', [])[:index+(output == 'CO')]
    if kind in {'MUXF7', 'MUXF8', 'INV'}:
        return [b for bs in inputs.values() for b in bs]
    if kind in ('RAM32M', 'RAM64M'):
        return inputs.get('ADDR' + output[-1], [])
    if kind in DIST:
        prefix = 'DPRA' if output == 'DPO' else 'A'
        return [b for p, bs in inputs.items() if re.fullmatch(prefix+r'\d*', p) for b in bs]
    if kind in SRL and output == 'Q':
        return [b for p, bs in inputs.items() if re.fullmatch(r'A\d*', p) for b in bs]
    if kind in ('IBUF', 'OBUF'):
        return inputs.get('I', [])
    if kind == 'OBUFT':
        return inputs.get('I', []) + inputs.get('T', [])
    # IOBUF read is an external source; bidirectional electrical feedback is
    # deliberately not modeled. Sequential state and clock infrastructure cut.
    return []


def analyze(top):
    cells = {n:c for n,c in top['cells'].items() if c['type'] != '$scopeinfo'}
    counts = Counter(c['type'] for c in cells.values())
    unsupported = sorted(set(counts) - FF - LUT - BRAM - DIST - SRL - INFRA - IO - COMB)
    if unsupported:
        raise AnalysisError('unsupported mapped primitives (no silent timing cuts): ' + ', '.join(unsupported))
    fanout = Counter()
    drivers = {}
    pred = {}
    endpoints = []
    clocks = set()
    sources = set()
    source_names = {}
    io_outputs = []
    for name, port in top.get('ports', {}).items():
        for i,b in enumerate(port['bits']):
            if type(b) is not int:
                continue
            if port['direction'] in ('input', 'inout'):
                sources.add(b)
                source_names[b] = (name, i)
            elif port['direction'] == 'output':
                io_outputs.append((name, i, b))
                fanout[b] += 1
    for cell, c in cells.items():
        kind = c['type']
        connections = c['connections']
        directions = c.get('port_directions', {})
        if set(connections) - set(directions):
            raise AnalysisError(f'missing port directions: {cell}')
        inputs = {p:bs for p,bs in connections.items() if directions[p] == 'input'}
        for p, bs in inputs.items():
            fanout.update(integer_bits(bs))
            cp = clock_port(kind, p)
            if cp is not None:
                clk = integer_bits(connections.get(cp, []))
                if len(clk) != 1:
                    continue  # disabled or constant-clocked port, not a clock domain
                clocks.add(clk[0])
                for i,b in enumerate(bs):
                    if type(b) is int:
                        endpoints.append((cell,p,i,b,clk[0]))
            if kind in FF and p == 'C' or kind in BRAM and p in ('CLKARDCLK','CLKBWRCLK') or kind in SRL and p == 'CLK' or kind in DIST and p == 'WCLK':
                clocks.update(integer_bits(bs))
        for p, bs in connections.items():
            if directions[p] != 'output':
                continue
            for i,b in enumerate(bs):
                if type(b) is not int:
                    continue
                if b in drivers:
                    raise AnalysisError(f'multiple drivers for bit {b}: {drivers[b]} and {cell}/{p}')
                drivers[b] = (cell,p,i)
                ds = integer_bits(dependencies(kind,p,i,inputs))
                if kind in COMB | DIST | SRL | {'IBUF','OBUF','OBUFT'} and ds:
                    pred[b] = tuple(sorted(set(ds)))
                else:
                    sources.add(b)
    # Select useful, deterministic pre-map aliases without retaining every
    # generated wire name (large designs can contain hundreds of thousands).
    alias = {}
    def alias_key(n):
        return (not bool(re.fullmatch(r'clk_\d+(?:p\d+)?', n)), n.startswith('$'), 'ram_mem' in n, -n.count('.'), len(n), n)
    for n, net in top.get('netnames', {}).items():
        bs = net['bits']
        for i,b in enumerate(bs):
            if type(b) is not int or b not in drivers and b not in fanout:
                continue
            label = n if len(bs) == 1 else f'{n}[{i + net.get("offset",0)}]'
            if b not in alias or alias_key(label) < alias_key(alias[b]):
                alias[b] = label
    def label(b):
        return alias.get(b, str(b))
    missing = sorted(set(fanout) - set(drivers) - sources)
    # Undriven inputs are reported, not assumed safe. They are cut as unknown
    # origins so the rest of the advisory analysis remains available.
    # Integer masks give exact distinct combinational cell counts, including
    # reconvergence, without repeatedly walking all upstream logic per sink.
    cell_id = {n:i for i,n in enumerate(sorted(cells))}
    visiting = set()
    @lru_cache(None)
    def metric(b):
        if b in visiting:
            raise AnalysisError(f'combinational cycle involving {label(b)}')
        visiting.add(b)
        try:
            f = 0 if b in clocks else fanout[b]
            if b not in pred:
                return (0, 0, f, math.log2(max(1,f)), None)
            children = [(x,metric(x)) for x in pred[b]]
            deepest, dm = max(children,key=lambda e:(e[1][0],e[1][3],-e[0]))
            cone = 1 << cell_id[drivers[b][0]]
            for _,m in children:
                cone |= m[1]
            return (1+dm[0],cone,max([f]+[m[2] for _,m in children]),math.log2(max(1,f))+max(m[3] for _,m in children),deepest)
        finally:
            visiting.remove(b)
    # Analyze every combinational output, even disconnected logic, for cycles.
    for b in pred:
        metric(b)
    def record(cell,port,index,b,clk):
        depth,cone,fo,weighted,_ = metric(b)
        return {'cell':cell,'port':port,'index':index,'bit':b,'signal':label(b),
                'actor':cells.get(cell,{}).get('attributes',{}).get('hdlname',''),
                'state_outputs': [label(q) for q in integer_bits(cells.get(cell,{}).get('connections',{}).get('Q',[]))] if cells.get(cell,{}).get('type') in FF else [],
                'clock_bit':clk,'clock':label(clk) if clk is not None else 'external-output',
                'depth':depth,'cone_cells':cone.bit_count(),'max_fanout':fo,
                'path_pressure':round(depth+weighted,6)}
    rows = [record(*e) for e in endpoints]
    rows += [record(n,'OUTPUT',i,b,None) for n,i,b in io_outputs]
    groups = defaultdict(list)
    for row in rows:
        groups[row['clock_bit']].append(row)
    for group in groups.values():
        unique = {row['bit']: row for row in group}
        for key in ('depth','cone_cells','max_fanout','path_pressure'):
            def ranks(items):
                counts = Counter(row[key] for row in items)
                out = {}
                start = 1
                for score in sorted(counts, reverse=True):
                    end = start + counts[score] - 1
                    out[score] = (start, end)
                    start = end + 1
                return out
            by_pin = ranks(group)
            by_net = ranks(unique.values())
            for row in group:
                row[key+'_rank'], row[key+'_rank_end'] = by_pin[row[key]]
                row[key+'_net_rank'], row[key+'_net_rank_end'] = by_net[row[key]]
        for row in group:
            row['domain_endpoints'] = len(group)
            row['domain_nets'] = len(unique)
    # Include witnesses for the longest structural paths of any selected sink.
    def witness(b):
        path = []
        while b is not None:
            driver = drivers.get(b)
            path.append({'signal':label(b),'driver':driver,'primitive':cells[driver[0]]['type'] if driver else 'external-or-unknown','fanout':fanout[b]})
            b = metric(b)[4]
        return list(reversed(path))
    rows.sort(key=lambda r:(r['path_pressure_rank']/r['domain_endpoints'],-r['path_pressure'],r['cell'],r['port'],r['index']))
    high = [{'signal':label(b),'bit':b,'fanout':f,'driver':drivers.get(b)} for b,f in fanout.most_common() if b not in clocks][:30]
    return {'schema':1,'method':'pre-route structural; conservative, unweighted primitive depth; fanout heuristic, not STA; tied ranks reported as intervals; unique-net ranks deduplicate shared sinks',
            'cell_types':dict(sorted(counts.items())),'clock_domains':[{ 'bit':b,'clock':label(b) if b is not None else 'external-output','endpoints':len(g)} for b,g in groups.items()],
            'undriven_bits':len(missing),'undriven_examples':[label(b) for b in missing[:20]],
            'endpoint_count':len(rows),'endpoints':rows,'high_fanout':high}, witness


def summarize(result, witness, limit=10):
    out = {k:v for k,v in result.items() if k != 'endpoints'}
    out['rankings'] = {}
    for metric in ('depth','cone_cells','max_fanout','path_pressure'):
        groups = defaultdict(list)
        for row in result['endpoints']:
            groups[row['clock_bit']].append(row)
        out['rankings'][metric] = []
        for g in groups.values():
            ordered = sorted(g,key=lambda r:(-r[metric],r['cell'],r['port'],r['index']))
            unique = {}
            for row in ordered:
                unique.setdefault(row['bit'], row)
            top = list(unique.values())[:limit]
            out['rankings'][metric].append({'clock':g[0]['clock'],'top':[{**r,'depth_witness':witness(r['bit'])} for r in top]})
    return out


def configure_parser(p):
    p.add_argument('netlist', type=Path, metavar='NETLIST', help='flat XC7 mapped JSON (e.g. Nix map/netlist.json)')
    p.add_argument('--module', default='top', help='mapped top module (default: top)')
    p.add_argument('--limit', type=int, default=5, help='unique signals per metric and domain (default: 5)')
    p.add_argument('--all-endpoints', action='store_true', help='include all endpoint pins in JSON')
    p.add_argument('--text',action='store_true',help='concise human-readable rankings instead of JSON')


def validate_options(args, p):
    if args.text and args.all_endpoints:
        p.error('--all-endpoints requires JSON output')
    if args.limit < 1:
        p.error('--limit must be positive')


def run_cli(args):
    try:
        start = perf_counter()
        result,witness = analyze(load_netlist(args.netlist,args.module))
        out = summarize(result,witness,args.limit)
        if args.all_endpoints:
            out['endpoints'] = result['endpoints']
        out['input_sha256'] = digest(args.netlist)
        out['input'] = str(args.netlist)
        out['elapsed_seconds'] = round(perf_counter()-start,3)
        if args.text:
            print(f"Structural analysis: {args.netlist} ({out['elapsed_seconds']:.3f} s)")
            print(f"{result['endpoint_count']} endpoint pins, {result['undriven_bits']} undriven bits; not timing signoff")
            for metric, groups in out['rankings'].items():
                print(f'\n{metric}:')
                for group in groups:
                    print(f"  {group['clock']}")
                    for row in group['top']:
                        print(f"    rank {row[metric+'_net_rank']}-{row[metric+'_net_rank_end']}/{row['domain_nets']}: {row[metric]}  {row['signal']} -> {row['cell']}/{row['port']}[{row['index']}]")
                        if row['state_outputs']:
                            print('      state: ' + ', '.join(row['state_outputs']))
                        if row['actor']:
                            print('      actor: ' + row['actor'])
        else:
            print(json.dumps(out,indent=2))
        return 0
    except (OSError,ValueError,KeyError,TypeError,RecursionError) as exc:
        print(f'netlist analysis: {exc}',file=sys.stderr)
        return 1


def main(argv=None):
    p = argparse.ArgumentParser(prog='fpga analyze', description=__doc__, allow_abbrev=False)
    configure_parser(p)
    args = p.parse_args(argv)
    validate_options(args, p)
    return run_cli(args)


if __name__ == '__main__':
    raise SystemExit(main())
