"""Fail-closed final-route acceptance for pinned nextpnr 93b4a527.

The pinned analyser runs with setup_only=false after routing. Its JSON does
not include min-delay violations; the completed route log supplies that
verdict. This is modeled timing, not vendor signoff or CDC verification.
"""
from collections import Counter
import json
import math
from pathlib import Path
import re
import struct


class TimingError(ValueError):
    pass


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise TimingError(f'Duplicate JSON key: {key}')
        result[key] = value
    return result


def read_json(path):
    return json.loads(Path(path).read_text(), object_pairs_hook=unique_object)


def frequency(value):
    return type(value) in (int, float) and 0 < value <= 1e6 and math.isfinite(value)


def check_setup(report, required, resolve):
    clocks = report.get('fmax') if isinstance(report, dict) else None
    if not isinstance(clocks, dict):
        raise TimingError('Missing routed fmax clock report')
    matched = {}
    for role, mhz in required.items():
        names = resolve(role, mhz, clocks)
        if len(names) != 1:
            raise TimingError(f'Required clock role {role}: expected exactly one match, found {len(names)} ({names})')
        name = names[0]
        clock = clocks[name]
        if (not isinstance(clock, dict) or not frequency(clock.get('constraint')) or
                abs(clock['constraint'] - mhz) >= 0.002):
            raise TimingError(f'Incorrect constraint for {role} ({name}); expected {mhz} MHz')
        matched[role] = name
    if len(set(matched.values())) != len(matched):
        raise TimingError('Multiple required roles resolve to the same clock')
    for name, clock in clocks.items():
        if (not isinstance(name, str) or not name or not isinstance(clock, dict) or
                not frequency(clock.get('achieved')) or not frequency(clock.get('constraint'))):
            raise TimingError(f'Invalid routed clock report: {name}')
        if clock['achieved'] < clock['constraint']:
            raise TimingError(f'Failed setup constraint: {name}')
    return matched


def check_route(report, log, *, clock_free=False):
    """Require the completed pinned final analysis, not a placement estimate."""
    if not isinstance(report, dict) or not isinstance(report.get('fmax'), dict):
        raise TimingError('Missing routed fmax clock report')
    if log.count('Info: Routing complete.') != 1 or log.count('Info: Program finished normally.') != 1:
        raise TimingError('Missing or ambiguous completed routing transcript')
    final = log.split('Info: Routing complete.', 1)[1]
    if not final.rstrip().endswith('Info: Program finished normally.'):
        raise TimingError('Incomplete final routing transcript')
    if re.search(r'(?im)^\s*(?:ERROR|Fatal):', log) or re.search(r'(?im)^.*(?:unrouted|failed to route)\b', final):
        raise TimingError('Routing errors reported')
    if 'Hold/min time violation' in log:
        raise TimingError('Routed hold timing failed')
    clocks = report['fmax']
    paths = report.get('critical_paths')
    details = report.get('detailed_net_timings')
    if not isinstance(paths, list) or not isinstance(details, list):
        raise TimingError('Missing detailed routed timing analysis')
    for path in paths:
        if (not isinstance(path, dict) or not isinstance(path.get('from'), str) or
                not isinstance(path.get('to'), str) or not isinstance(path.get('path'), list) or
                not path['path']):
            raise TimingError('Malformed routed critical path')
        for segment in path['path']:
            if (not isinstance(segment, dict) or not isinstance(segment.get('type'), str) or
                    type(segment.get('delay')) not in (int, float) or not math.isfinite(segment['delay'])):
                raise TimingError('Malformed routed critical path segment')
    for net in details:
        if (not isinstance(net, dict) or not isinstance(net.get('net'), str) or
                not isinstance(net.get('event'), str) or not isinstance(net.get('endpoints'), list)):
            raise TimingError('Malformed detailed net timing')
        for ep in net['endpoints']:
            if not isinstance(ep, dict) or not isinstance(ep.get('event'), str):
                raise TimingError('Malformed detailed timing endpoint')
            delay = ep.get('delay')
            if (not isinstance(delay, list) or len(delay) != 2 or
                    any(type(v) not in (int, float) or not math.isfinite(v) for v in delay) or delay[0] > delay[1]):
                raise TimingError('Malformed minimum/maximum endpoint delay')
    if clock_free:
        if clocks or any(isinstance(p, dict) and (str(p.get('from', '')).startswith(('posedge ', 'negedge ')) or str(p.get('to', '')).startswith(('posedge ', 'negedge '))) for p in paths):
            raise TimingError('Clock-free classification contradicts routed timing')
        hold = 'not-applicable'
    else:
        if not clocks or not details:
            raise TimingError('Hold timing not analyzed: no modeled clock paths')
        rates = {}
        pattern = re.compile(r"Max frequency for clock\s+'([^']+)':\s*([0-9.]+) MHz \((PASS|FAIL) at ([0-9.]+) MHz\)")
        for line in final.splitlines():
            if 'Max frequency for clock' not in line:
                continue
            match = pattern.search(line)
            if not match:
                raise TimingError('Malformed final clock transcript')
            name, achieved, status, constraint = match.groups()
            if status != 'PASS':
                raise TimingError(f'Failed setup constraint: {name}')
            pair = (float(achieved), float(constraint))
            if name in rates and rates[name] != pair:
                raise TimingError(f'Conflicting final clock transcript: {name}')
            rates[name] = pair
        if set(rates) != set(clocks):
            raise TimingError('Final clock transcript and structured report disagree')
        for name, clock in clocks.items():
            if (not isinstance(clock, dict) or not frequency(clock.get('achieved')) or
                    not frequency(clock.get('constraint')) or clock['achieved'] < clock['constraint']):
                raise TimingError(f'Invalid or failed routed clock: {name}')
            if any(abs(a-b) > 0.011 for a,b in zip(rates[name], (clock['achieved'], clock['constraint']))):
                raise TimingError(f'Final clock transcript and report disagree: {name}')
            events = {f'posedge {name}', f'negedge {name}'}
            if not any(isinstance(p, dict) and p.get('from') in events and p.get('to') in events
                       and isinstance(p.get('path'), list) and len(p['path']) >= 2
                       and isinstance(p['path'][0], dict) and p['path'][0].get('type') == 'clk-to-q'
                       and isinstance(p['path'][-1], dict) and p['path'][-1].get('type') == 'setup'
                       for p in paths):
                raise TimingError(f'Hold timing not analyzed: missing modeled interior path for {name}')
            if not re.search(r"Critical path report for clock\s+'" + re.escape(name) + r"'", final):
                raise TimingError(f'Hold timing not analyzed: missing final path transcript for {name}')
        hold = 'passed-modeled-paths'
    resources = report.get('utilization')
    if not isinstance(resources, dict) or not resources:
        raise TimingError('Missing routed resource utilization')
    for name, row in resources.items():
        if (not isinstance(row, dict) or type(row.get('used')) is not int or
                type(row.get('available')) is not int or not 0 <= row['used'] <= row['available']):
            raise TimingError(f'Invalid or exceeded resource capacity: {name}')
    return {'routing': 'passed', 'setup': 'not-applicable' if clock_free else 'passed',
            'hold': hold, 'hold_violations': None if clock_free else 0,
            'timing_scope': 'pinned nextpnr modeled same/related-clock paths; not vendor signoff',
            'clocks': clocks, 'utilization': resources}


def top_module(netlist):
    try:
        top = netlist['modules']['top']
        if not isinstance(top['cells'], dict) or not isinstance(top['netnames'], dict):
            raise TypeError
        return top
    except (KeyError, TypeError) as exc:
        raise TimingError('Malformed mapped top netlist') from exc


def clock_aliases(top, root):
    """Follow only transparent clock buffers, never arbitrary combinational logic."""
    nets = top['netnames']
    if root not in nets or len(nets[root]['bits']) != 1:
        return set()
    bits = set(nets[root]['bits'])
    changed = True
    while changed:
        changed = False
        for cell in top['cells'].values():
            if cell['type'] not in ('IBUF', 'BUFG', 'BUFH'):
                continue
            con = cell['connections']
            if len(con.get('I', [])) == len(con.get('O', [])) == 1 and con['I'][0] in bits and con['O'][0] not in bits:
                bits.add(con['O'][0])
                changed = True
    return {name for name, net in nets.items() if len(net['bits']) == 1 and net['bits'][0] in bits}


def generic_clock_resolver(top):
    def resolve(role, mhz, clocks):
        # Board-generated clock names are stable; reported aliases are not.
        root = 'clk_100p0' if role == 'board' else ('clk_' + str(float(mhz)).replace('.', 'p') if role == 'pixel' else role)
        return sorted(clock_aliases(top, root).intersection(clocks))
    return resolve


def check_basys3_resources(top):
    """Audit mapped primitive counts against the actual XC7A35T capacity.

    The routing database uses a larger die alias, so its utilization limits
    alone are not sufficient for the named board's resource contract.
    """
    counts = Counter(cell['type'] for cell in top['cells'].values())
    resources = {
        'luts': sum(counts[f'LUT{i}'] for i in range(1, 7)) + counts['LUT6_2'],
        'flip_flops': sum(n for name, n in counts.items() if name.startswith(('FD', 'LD'))),
        'bram18_equivalents': 2 * (counts['RAMB36E1'] + counts['FIFO36E1']) + counts['RAMB18E1'] + counts['FIFO18E1'],
        'dsp': counts['DSP48E1'],
    }
    limits = {'luts': 20800, 'flip_flops': 41600, 'bram18_equivalents': 100, 'dsp': 90}
    for name, used in resources.items():
        if used > limits[name]:
            raise TimingError(f'XC7A35T mapped resource capacity exceeded: {name} ({used}/{limits[name]})')
    return {name: {'used': used, 'available': limits[name]} for name, used in resources.items()}


def check_clock_free(top):
    # Conservative allowlist: only stateless mapped primitives are admitted.
    allowed = {'$scopeinfo', 'IBUF', 'OBUF', 'IOBUF', 'INV', 'CARRY4', 'MUXF7', 'MUXF8', 'GND', 'VCC', 'LUT1', 'LUT2', 'LUT3', 'LUT4', 'LUT5', 'LUT6', 'LUT6_2'}
    unexpected = sorted({cell['type'] for cell in top['cells'].values()} - allowed)
    if unexpected:
        raise TimingError(f'Clock-free design contains unclassified/stateful cells: {unexpected}')


def check_device(path, part):
    if part != 'xc7a35tcpg236-1':
        raise TimingError(f'No device identity contract for {part}')
    data = Path(path).read_bytes()
    sync = bytes.fromhex('aa995566')
    if part.encode() not in data[:512] or sync not in data or struct.pack('>II', 0x30018001, 0x0362D093) not in data[data.index(sync):]:
        raise TimingError('Bitstream device identity mismatch')
