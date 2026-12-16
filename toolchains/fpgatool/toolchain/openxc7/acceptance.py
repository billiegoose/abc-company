"""Fail-closed final-route acceptance for pinned nextpnr 93b4a527.

The pinned analyser runs with setup_only=false after routing. Its JSON does
not include min-delay violations; the completed route log supplies that
verdict. This is modeled timing, not vendor signoff or CDC verification.
"""
from collections import Counter
import csv
import io
import json
import math
from pathlib import Path
import re
import struct


class TimingError(ValueError):
    pass


INDICATOR_PORTS = ('clk_100p0', *(f'LD{i}' for i in range(16)), *(f'AN{i}' for i in range(4)),
                   'CA', 'CB', 'CC', 'CD', 'CE', 'CF', 'CG', 'DP')


def indicator_pin_map(board_xdc):
    pairs = re.findall(r'^set_property LOC (\w+) \[get_ports (\w+)\]$', board_xdc, re.M)
    entries = [(port, pin) for pin, port in pairs if port in INDICATOR_PORTS]
    expected = dict(entries)
    if len(entries) != len(INDICATOR_PORTS) or set(expected) != set(INDICATOR_PORTS) or len(set(expected.values())) != len(expected):
        raise ValueError('incomplete or ambiguous Basys 3 indicator pin map')
    return expected


def check_indicator_pads(top, board_xdc, package_pins):
    expected = indicator_pin_map(board_xdc)
    sites = {}
    rows = csv.DictReader(io.StringIO(package_pins))
    if not {'site', 'pin'}.issubset(rows.fieldnames or ()):
        raise TimingError('missing package pin database columns')
    for row in rows:
        site, pin = row['site'], row['pin']
        if site and re.fullmatch(r'IOB_X\d+Y\d+', site):
            if site in sites or not pin:
                raise TimingError('ambiguous package pin database')
            sites[site] = pin
    pads = {name: cell for name, cell in top['cells'].items() if cell['type'] == 'PAD'}
    ports = top['ports']
    if set(pads) != set(ports) or set(ports) != set(expected):
        raise TimingError('unexpected Basys 3 indicator port or pad inventory')
    bels = set()
    for name, pin in expected.items():
        pad, port = pads[name], ports[name]
        attrs = pad['attributes']
        direction = 'input' if name == 'clk_100p0' else 'output'
        bel = re.fullmatch(r'(IOB_X\d+Y\d+)/IOB33[MS]?\.PAD', attrs.get('NEXTPNR_BEL', ''))
        site = bel[1] if bel else None
        actual_pin = sites.get(site)
        if (port['direction'] != direction or pad['connections'].get('PAD') != port['bits'] or
                len(port['bits']) != 1 or attrs.get('LOC') != pin or
                attrs.get('IOSTANDARD') != 'LVCMOS33' or actual_pin != pin or site in bels):
            raise TimingError(f'wrong Basys 3 routed pad or I/O standard for {name} (expected {pin}, routed {actual_pin})')
        bels.add(site)
    return expected


VGA_PORTS = tuple(f'VGA_{color}{i}' for color in 'RGB' for i in range(4)) + ('VGA_HS', 'VGA_VS')
STANDARD_PORTS = {
    **{f'examples/vga-{mode}-bars': {'clk_100p0': 'input', **dict.fromkeys(VGA_PORTS, 'output')}
       for mode in ('480p', '600p', '720p', '1080p')},
    'fpgatool/mouse-demo': {'clk_100p0': 'input', **dict.fromkeys(VGA_PORTS, 'output'),
                           'PS2Clk': 'inout', 'PS2Data': 'inout'},
    'fpgatool/uart-echo': {'clk_100p0': 'input', **dict.fromkeys(INDICATOR_PORTS[1:], 'output'),
                          'RsRx': 'input', 'RsTx': 'output'},
}


def check_standard_pads(target, mapped, routed, board_xdc, package_pins):
    directions = STANDARD_PORTS[target]
    locs = re.findall(r'^set_property LOC (\w+) \[get_ports (\w+)\]$', board_xdc, re.M)
    standards = re.findall(r'^set_property IOSTANDARD (\w+) \[get_ports (\w+)\]$', board_xdc, re.M)
    entries = [(port, pin) for pin, port in locs if port in directions]
    io_entries = [(port, standard) for standard, port in standards if port in directions]
    expected = dict(entries)
    if (len(entries) != len(directions) or set(expected) != set(directions)
            or len(set(expected.values())) != len(expected) or len(io_entries) != len(directions)
            or dict(io_entries) != dict.fromkeys(directions, 'LVCMOS33')):
        raise TimingError('invalid standard target board constraints')
    sites = {}
    rows = csv.DictReader(io.StringIO(package_pins))
    if not {'site', 'pin'}.issubset(rows.fieldnames or ()):
        raise TimingError('missing package pin database columns')
    for row in rows:
        site, pin = row['site'], row['pin']
        if site and re.fullmatch(r'IOB_X\d+Y\d+', site):
            if site in sites or not pin:
                raise TimingError('ambiguous package pin database')
            sites[site] = pin
    pads = {name: cell for name, cell in routed['cells'].items() if cell['type'] == 'PAD'}
    if any(set(ports) != set(directions) for ports in (mapped['ports'], routed['ports'], pads)):
        raise TimingError('unexpected standard target port or pad inventory')
    occupied = set()
    for name, direction in directions.items():
        port, pad = routed['ports'][name], pads[name]
        attrs = pad['attributes']
        bel = re.fullmatch(r'(IOB_X\d+Y\d+)/IOB33[MS]?\.PAD', attrs.get('NEXTPNR_BEL', ''))
        if (not bel or bel[1] in occupied or sites.get(bel[1]) != expected[name]
                or attrs.get('LOC') != expected[name] or attrs.get('IOSTANDARD') != 'LVCMOS33'
                or port['direction'] != direction or mapped['ports'][name]['direction'] != direction
                or len(port['bits']) != 1 or len(mapped['ports'][name]['bits']) != 1
                or pad['connections'].get('PAD') != port['bits']):
            raise TimingError(f'wrong standard target routed pad: {name}')
        occupied.add(bel[1])
    return expected


FLASH_PINS = {'QspiCSn': 'K19', 'QspiDQ0': 'D18', 'QspiDQ1': 'D19',
              'QspiDQ2': 'G18', 'QspiDQ3': 'F18'}


def check_flash_pads(mapped, routed, package_pins):
    """Require actual flash pads and fabric-driven configuration clock."""
    sites = {}
    rows = csv.DictReader(io.StringIO(package_pins))
    if not {'site', 'pin'}.issubset(rows.fieldnames or ()):
        raise TimingError('missing package pin database columns')
    for row in rows:
        site, pin = row['site'], row['pin']
        if site and re.fullmatch(r'IOB_X\d+Y\d+', site):
            if site in sites or not pin:
                raise TimingError('ambiguous package pin database')
            sites[site] = pin
    result = {}
    for name, pin in FLASH_PINS.items():
        port = routed['ports'].get(name, {})
        pad = routed['cells'].get(name, {})
        attrs = pad.get('attributes', {})
        bel = re.fullmatch(r'(IOB_X\d+Y\d+)/IOB33[MS]?\.PAD', attrs.get('NEXTPNR_BEL', ''))
        if (pad.get('type') != 'PAD' or not bel or sites.get(bel[1]) != pin or
                attrs.get('LOC') != pin or attrs.get('IOSTANDARD') != 'LVCMOS33' or
                len(port.get('bits', [])) != 1 or pad.get('connections', {}).get('PAD') != port['bits'] or
                port.get('direction') != ('output' if name == 'QspiCSn' else 'inout')):
            raise TimingError(f'wrong routed flash pad: {name}')
        result[name] = pin
    startups = [(n,c) for n,c in mapped['cells'].items() if c['type'] == 'STARTUPE2']
    routed_startups = [(n,c) for n,c in routed['cells'].items() if c['type'] == 'STARTUP_STARTUP']
    if len(startups) != 1 or len(routed_startups) != 1:
        raise TimingError('expected exactly one mapped and routed STARTUPE2')
    name, startup = startups[0]
    routed_name, physical = routed_startups[0]
    if name != routed_name or physical.get('attributes',{}).get('X_ORIG_TYPE') != 'STARTUPE2' or physical.get('attributes',{}).get('NEXTPNR_BEL') != 'STARTUP_X0Y0/STARTUP':
        raise TimingError('wrong routed STARTUPE2 identity')
    def driver(top, cell, port, routed_stage, mapped_type=None):
        bits=cell['connections'].get(port,[])
        if len(bits)!=1 or type(bits[0]) is not int:
            raise TimingError(f'STARTUPE2 {port} must be fabric-driven')
        drivers=[(n,c,p) for n,c in top['cells'].items() for p,b in c.get('connections',{}).items() if c.get('port_directions',{}).get(p)=='output' and bits[0] in b]
        if len(drivers)!=1:
            raise TimingError(f'STARTUPE2 {port} requires a unique fabric driver')
        n,c,p=drivers[0]
        if routed_stage:
            attrs=c.get('attributes',{})
            if mapped_type == 'FDRE':
                valid=(c['type']=='SLICE_FFX' and p=='Q'
                       and attrs.get('X_ORIG_TYPE')=='FDRE'
                       and bool(re.fullmatch(r'SLICE_X\d+Y\d+/[A-D]5?FF',attrs.get('NEXTPNR_BEL',''))))
            else:
                valid=c['type']=='SLICE_LUTX' and p in ('O5','O6') and bool(re.fullmatch(r'SLICE_X\d+Y\d+/[A-D][56]LUT',attrs.get('NEXTPNR_BEL','')))
        else:
            # A sole flash owner can drive registered SCK directly, while
            # synthesis represents a one-input LUT inversion as INV. Both
            # remain real fabric drivers; constants are still forbidden.
            valid=((bool(re.fullmatch(r'LUT[1-6]',c['type'])) or c['type']=='INV') and p=='O'
                   or port=='USRCCLKO' and c['type']=='FDRE' and p=='Q')
        if not valid:
            raise TimingError(f'STARTUPE2 {port} is not driven by a reviewed fabric driver')
        return n,c['type']
    bindings={}
    for port in ('USRCCLKO','USRCCLKTS'):
        mapped_driver,mapped_type=driver(mapped,startup,port,False)
        routed_driver,_=driver(routed,physical,port,True,mapped_type)
        if mapped_driver!=routed_driver:
            raise TimingError(f'STARTUPE2 {port} driver differs after routing')
        bindings[port]=mapped_driver
    if len(set(bindings.values()))!=2:
        raise TimingError('configuration clock and tristate require distinct drivers')
    return {'pads':result,'startup_fabric_clock':True,'startup_drivers':bindings}


def check_flash_packed_features(fasm):
    lines=[line.split('#',1)[0].strip() for line in fasm.splitlines()]
    prefix='LIOB33_X0Y47.IOB_Y1.PULLTYPE.'
    features=[line for line in lines if line.startswith(prefix)]
    if features != [prefix+'PULLUP']:
        raise TimingError('packed QspiDQ1 pull-up is missing, disabled or ambiguous')
    for feature in ('CFG_CENTER_MID_X46Y32.STARTUP.USRCCLKO_CONNECTED',):
        if lines.count(feature)!=1:
            raise TimingError('packed STARTUPE2 clock connectivity missing or ambiguous')
    for port in ('USRCCLKO','USRCCLKTS'):
        if len([line for line in lines if line.startswith('CFG_CENTER_MID_X46Y32.CFG_CENTER_STARTUP_'+port+'.')])!=1:
            raise TimingError(f'packed STARTUPE2 {port} route missing or ambiguous')
    return {'dq1_pullup':True,'startup_clock_and_tristate':True}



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


def event_clock(event):
    edge, _, clock = event.partition(' ')
    return clock if edge in ('posedge', 'negedge') and clock else None


def routed_net_bit(routed, name):
    """Detailed nextpnr reports refer to scalar nets in the packed design."""
    net = routed['netnames'].get(name)
    bits = net.get('bits') if isinstance(net, dict) else None
    if not isinstance(bits, list) or len(bits) != 1 or type(bits[0]) is not int:
        raise TimingError(f'Invalid detailed timing routed net: {name!r}')
    return bits[0]


def check_routed_port(routed, cell_name, port, bit, *, driver):
    role = 'driver' if driver else 'endpoint'
    cell = routed['cells'].get(cell_name) if isinstance(cell_name, str) else None
    if not isinstance(cell, dict) or not isinstance(port, str) or not port:
        raise TimingError(f'Invalid detailed timing routed {role}: {cell_name!r}.{port!r}')
    connections = cell.get('connections')
    directions = cell.get('port_directions')
    bits = connections.get(port) if isinstance(connections, dict) else None
    direction = directions.get(port) if isinstance(directions, dict) else None
    allowed = ('output', 'inout') if driver else ('input', 'inout')
    if (not isinstance(bits, list) or bits != [bit] or direction not in allowed):
        raise TimingError(f'Detailed timing routed {role} port is missing, disconnected or has wrong direction: {cell_name}.{port}')


def final_route_analysis(log):
    """Locate final timing after the pinned router's legal-route checks."""
    legacy = 'Info: Routing complete.'
    router2 = 'Info: Router2 time '
    if log.count(legacy) + log.count(router2) != 1:
        raise TimingError('Missing or ambiguous completed routing transcript')
    if legacy in log:
        if 'Info: Running router2...' in log:
            raise TimingError('Ambiguous router completion transcript')
        return log.split(legacy, 1)[1]
    # Router2 logs its checksum and elapsed time only after checkRoutedDesign.
    # Also require the final negotiation iteration to have no remaining wire,
    # shared-resource, timing-ripup or architecture binding failures.
    completion = re.search(r'(?m)^Info: Checksum: 0x[0-9a-f]{8}\n'
                           r'Info: Router2 time [0-9]+\.[0-9]{2}s\n', log)
    start = 'Info: Running router2...\n'
    if completion is None or log.count(start) != 1 or log.index(start) >= completion.start():
        raise TimingError('Incomplete Router2 legal-route transcript')
    iterations = [line for line in log[log.index(start):completion.start()].splitlines()
                  if re.match(r'^Info:\s+iter=', line)]
    final = re.fullmatch(r'Info: +iter=[0-9]+ wires=[0-9]+ overused=0 overuse=0'
                         r'(?: resources=[0-9]+ overused=0 overuse=0)?'
                         r'(?: tmgfail=0)? archfail=0', iterations[-1] if iterations else '')
    if final is None:
        raise TimingError('Router2 final iteration is missing or not legal')
    return log[completion.end():]


def check_route(report, log, routed, *, clock_free=False):
    """Require the completed pinned final analysis, not a placement estimate."""
    if not isinstance(report, dict) or not isinstance(report.get('fmax'), dict):
        raise TimingError('Missing routed fmax clock report')
    if log.count('Info: Program finished normally.') != 1:
        raise TimingError('Missing or ambiguous completed routing transcript')
    final = final_route_analysis(log)
    if not final.rstrip().endswith('Info: Program finished normally.'):
        raise TimingError('Incomplete final routing transcript')
    if re.search(r'(?im)^\s*(?:ERROR|Fatal):', log) or re.search(r'(?im)^.*(?:unrouted|failed to route)\b', final):
        raise TimingError('Routing errors reported')
    if 'Hold/min time violation' in log:
        raise TimingError('Routed hold timing failed')
    routed = top_module(routed)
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
    detailed_domains = set()
    detailed_clock_events = set()
    endpoint_count = 0
    for net in details:
        if (not isinstance(net, dict) or not isinstance(net.get('net'), str) or not net['net'] or
                not isinstance(net.get('event'), str) or not isinstance(net.get('endpoints'), list) or
                not net['endpoints']):
            raise TimingError('Malformed detailed net timing')
        bit = routed_net_bit(routed, net['net'])
        check_routed_port(routed, net.get('driver'), net.get('port'), bit, driver=True)
        launch = event_clock(net['event'])
        if launch is not None:
            detailed_clock_events.add(launch)
        for ep in net['endpoints']:
            if (not isinstance(ep, dict) or not isinstance(ep.get('event'), str) or
                    not isinstance(ep.get('cell'), str) or not ep['cell'] or
                    not isinstance(ep.get('port'), str) or not ep['port']):
                raise TimingError('Malformed detailed timing endpoint')
            check_routed_port(routed, ep['cell'], ep['port'], bit, driver=False)
            endpoint_count += 1
            delay = ep.get('delay')
            if (not isinstance(delay, list) or len(delay) != 2 or
                    any(type(v) not in (int, float) or not math.isfinite(v) for v in delay) or delay[0] > delay[1]):
                raise TimingError('Malformed minimum/maximum endpoint delay')
            # Both sides must be actual clock events. Cross-domain evidence
            # is legitimate (e.g. JTAG UPDATE), but async-only data is not.
            capture = event_clock(ep['event'])
            if capture is not None:
                detailed_clock_events.add(capture)
            if launch in clocks and capture in clocks:
                detailed_domains.update((launch, capture))
    if clock_free:
        if clocks or detailed_clock_events or any(isinstance(p, dict) and (str(p.get('from', '')).startswith(('posedge ', 'negedge ')) or str(p.get('to', '')).startswith(('posedge ', 'negedge '))) for p in paths):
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
            if name not in detailed_domains:
                raise TimingError(f'Missing detailed endpoint evidence for clock {name}')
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
            'clocks': clocks, 'utilization': resources,
            'detailed_timing_connectivity': {'nets': len(details), 'endpoints': endpoint_count}}


def top_module(netlist):
    try:
        top = netlist['modules']['top']
        if not isinstance(top['cells'], dict) or not isinstance(top['netnames'], dict):
            raise TypeError
        return top
    except (KeyError, TypeError) as exc:
        raise TimingError('Malformed top netlist') from exc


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


# UG474 distributed RAM configurations: charge each instance independently,
# without assuming compatible address/enable sharing or dual-SRL packing.
MEMORY_LUT_COST = {
    'RAM16X1S': 1, 'RAM16X1D': 2, 'RAM16X2S': 1,
    'RAM16X4S': 2, 'RAM16X8S': 4,
    'RAM32X1S': 1, 'RAM32X1D': 2, 'RAM32X2S': 1,
    'RAM32X4S': 2, 'RAM32X8S': 4, 'RAM32M': 4,
    'RAM64X1S': 1, 'RAM64X1D': 2, 'RAM64X2S': 2,
    'RAM64M': 4, 'RAM128X1S': 2, 'RAM128X1D': 4,
    'RAM256X1S': 4, 'SRL16E': 1, 'SRLC16E': 1, 'SRLC32E': 1,
}
for _name in ('RAM16X1S', 'RAM16X1D', 'RAM32X1S', 'RAM32X1D', 'RAM64X1S', 'RAM64X1D', 'RAM128X1S', 'SRL16E', 'SRLC16E'):
    MEMORY_LUT_COST[_name + '_1'] = MEMORY_LUT_COST[_name]
STATELESS = {'$scopeinfo', 'IBUF', 'IBUFDS', 'OBUF', 'OBUFDS', 'OBUFT', 'OBUFTDS', 'IOBUF', 'IOBUFDS', 'INV', 'CARRY4', 'MUXF7', 'MUXF8', 'GND', 'VCC', 'LUT1', 'LUT2', 'LUT3', 'LUT4', 'LUT5', 'LUT6', 'LUT6_2'}
CLOCK_PORTS = {name: ('C',) for name in ('FDRE', 'FDSE', 'FDCE', 'FDPE', 'FDRSE', 'FDCPE', 'IDDR', 'ODDR')}
CLOCK_PORTS.update({name + '_1': ('C',) for name in ('FDRE', 'FDSE', 'FDCE', 'FDPE', 'FDRSE', 'FDCPE')})
CLOCK_PORTS.update({name: ('G',) for name in ('LDCE', 'LDPE', 'LDCPE')})
CLOCK_PORTS.update({name: ('CLK',) if name.startswith('SRL') else ('WCLK',) for name in MEMORY_LUT_COST})
CLOCK_PORTS.update({
    'RAMB18E1': ('CLKARDCLK', 'CLKBWRCLK'), 'RAMB36E1': ('CLKARDCLK', 'CLKBWRCLK'),
    'FIFO18E1': ('RDCLK', 'WRCLK'), 'FIFO36E1': ('RDCLK', 'WRCLK'),
    'DSP48E1': ('CLK',), 'MMCME2_ADV': ('DCLK', 'PSCLK'), 'PLLE2_ADV': ('DCLK',),
    'ISERDESE2': ('CLK', 'CLKB', 'CLKDIV', 'CLKDIVP', 'OCLK', 'OCLKB'),
    'OSERDESE2': ('CLK', 'CLKDIV'), 'IDELAYE2': ('C',), 'ODELAYE2': ('C',),
    'IDELAYCTRL': ('REFCLK',), 'STARTUPE2': ('CLK',),
})
# Clock generation/forwarding is not a fabric sequential consumer. Dynamic
# MMCM/PLL control ports above are audited separately when active.
CLOCK_INFRA = {'BUFG', 'BUFH', 'BUFGCE', 'BUFHCE', 'BUFGCTRL', 'BUFR', 'BUFIO', 'MMCME2_BASE', 'PLLE2_BASE', 'BSCANE2'}
OPTIONAL_CLOCK_PORTS = {'ISERDESE2': {'CLKDIVP', 'OCLK', 'OCLKB'}, 'STARTUPE2': {'CLK'}}


def check_primitive_types(top):
    unknown = sorted({c['type'] for c in top['cells'].values()} - STATELESS - CLOCK_INFRA - CLOCK_PORTS.keys())
    if unknown:
        raise TimingError(f'Unclassified mapped primitives: {unknown}')


def sequential_domains(top):
    check_primitive_types(top)
    domains = {}
    for name, cell in top['cells'].items():
        typ = cell['type']
        for port in CLOCK_PORTS.get(typ, ()):
            bits = cell.get('connections', {}).get(port, [])
            if not bits and port in OPTIONAL_CLOCK_PORTS.get(typ, set()):
                continue
            if len(bits) != 1 or (type(bits[0]) is not int and bits[0] not in ('0', '1')):
                raise TimingError(f'Invalid sequential clock connection: {name}.{port}')
            if bits[0] in ('0', '1'):
                continue  # No switching clock can launch or capture data.
            domains.setdefault(bits[0], []).append((name, typ, port))
    return domains


def raster_user1_exception(top, bit, consumers, report, log):
    """Only the existing USER1 SPI bridge's two CDC capture registers.

    No blanket suffix or JTAG-domain exception: check physical driver, data
    sources, consumers, and lack of combinational feedback to either register.
    """
    cells = top['cells']
    aliases = {n for n, v in top['netnames'].items() if v['bits'] == [bit]}
    names = [n for n in aliases if re.search(r'\.fpgatool_board_basys3_jtag_flash_spi_bridge_[^.]+\.drck$', n)]
    if len(names) != 1 or len(consumers) != 2 or any(t != 'FDCE' or p != 'C' for _,t,p in consumers):
        return None
    name = names[0]
    def drivers(target):
        return [(n,c,p) for n,c in cells.items() for p,d in c.get('port_directions', {}).items()
                if d == 'output' and target in c.get('connections', {}).get(p, [])]
    ds = drivers(bit)
    if len(ds) != 1 or ds[0][1]['type'] != 'BUFG' or ds[0][2] != 'O':
        return None
    source = ds[0][1]['connections'].get('I', [])
    if len(source) != 1:
        return None
    ds = drivers(source[0])
    if len(ds) != 1 or ds[0][1]['type'] != 'BSCANE2' or ds[0][2] != 'DRCK':
        return None
    bscan = ds[0][1]
    chain = bscan.get('parameters', {}).get('JTAG_CHAIN', '')
    if not isinstance(chain, str) or not re.fullmatch(r'[01]+', chain) or int(chain, 2) != 1:
        return None
    regs = [cells[n]['connections'] for n,_,_ in consumers]
    tdi = bscan['connections'].get('TDI', [])
    if len(tdi) != 1 or type(tdi[0]) is not int or sum(r.get('D') == tdi for r in regs) != 1:
        return None
    if not any(r.get('D') == ['1'] for r in regs) or any(regs[0].get(p) != regs[1].get(p) for p in ('CE', 'CLR')):
        return None
    # Check that neither capture Q can feed either capture input through
    # combinational logic. Stop at modeled sequential/clock-source boundaries.
    reachable = {b for r in regs for b in r.get('Q', []) if type(b) is int}
    if len(reachable) != 2:
        return None
    comb = [c for c in cells.values() if c['type'] in STATELESS and c['type'] != '$scopeinfo']
    changed = True
    while changed:
        changed = False
        for c in comb:
            con = c.get('connections', {}); directions = c.get('port_directions', {})
            if set(con) - directions.keys():
                return None
            if any(b in reachable for p,bs in con.items() if directions[p] in ('input','inout') for b in bs):
                outputs = {b for p,bs in con.items() if directions[p] in ('output','inout') for b in bs if type(b) is int}
                if not outputs <= reachable:
                    reachable.update(outputs); changed = True
    if any(b in reachable for r in regs for p in ('D','CE','CLR') for b in r.get(p, [])):
        return None
    final = log.split('Info: Routing complete.', 1)[-1]
    if f"Clock '{name}' has no interior paths" not in final:
        return None
    pairs = [(event_clock(p['from']), event_clock(p['to'])) for p in report['critical_paths']]
    covered = set(report['fmax'])
    if ((name, name) in pairs or not any(a == name and b in covered for a,b in pairs) or
            not any(b == name and a in covered for a,b in pairs)):
        return None
    return {'clock': name, 'classification': 'USER1 SPI capture CDC; no interior paths',
            'consumers': [n for n,_,_ in consumers], 'hold': 'not-analyzed-interior'}


def check_sequential_coverage(top, report, log, *, raster=False):
    domains = sequential_domains(top)
    covered_bits = {}
    # Only mapped aliases and forward transparent clock-buffer propagation.
    for name in report['fmax']:
        for alias in clock_aliases(top, name):
            bit = top['netnames'][alias]['bits'][0]
            if type(bit) is int:
                covered_bits.setdefault(bit, set()).add(name)
    matched = {}; exceptions = []
    for bit, consumers in domains.items():
        names = covered_bits.get(bit, set())
        if len(names) == 1:
            matched.setdefault(next(iter(names)), []).extend(consumers)
            continue
        if not names and raster and not exceptions:
            exception = raster_user1_exception(top, bit, consumers, report, log)
            if exception:
                exceptions.append(exception); continue
        raise TimingError(f'Uncovered or ambiguous sequential clock domain bit {bit}: {consumers[:4]} (reported matches {sorted(names)})')
    if set(matched) != set(report['fmax']):
        raise TimingError('Reported clock has no mapped sequential consumers')
    return {'covered': {name: len(cells) for name,cells in sorted(matched.items())}, 'exceptions': exceptions}


def check_basys3_resources(top):
    """Charge LUT memory and SRLs to both total LUT and SLICEM capacity."""
    check_primitive_types(top)
    counts = Counter(cell['type'] for cell in top['cells'].values())
    memory_luts = sum(counts[name] * cost for name,cost in MEMORY_LUT_COST.items())
    resources = {
        'luts': sum(counts[f'LUT{i}'] for i in range(1, 7)) + counts['LUT6_2'] + memory_luts,
        'slicem_luts': memory_luts,
        'flip_flops': sum(n for name, n in counts.items() if name.startswith(('FD', 'LD'))),
        'bram18_equivalents': 2 * (counts['RAMB36E1'] + counts['FIFO36E1']) + counts['RAMB18E1'] + counts['FIFO18E1'],
        'dsp': counts['DSP48E1'],
    }
    limits = {'luts': 20800, 'slicem_luts': 6400, 'flip_flops': 41600, 'bram18_equivalents': 100, 'dsp': 90}
    for name, used in resources.items():
        if used > limits[name]:
            raise TimingError(f'XC7A35T mapped resource capacity exceeded: {name} ({used}/{limits[name]})')
    return {name: {'used': used, 'available': limits[name]} for name, used in resources.items()}


def check_clock_free(top):
    unexpected = sorted({cell['type'] for cell in top['cells'].values()} - STATELESS)
    if unexpected:
        raise TimingError(f'Clock-free design contains unclassified/stateful cells: {unexpected}')


def check_device(path, part, *, vivado=False):
    if part != 'xc7a35tcpg236-1':
        raise TimingError(f'No device identity contract for {part}')
    data = Path(path).read_bytes()
    sync = bytes.fromhex('aa995566')
    # Vivado's tagged part field omits the xc prefix and speed grade.
    header_part = b'b\x00\x0c7a35tcpg236\x00' if vivado else part.encode()
    if (header_part not in data[:512] or sync not in data
            or struct.pack('>II', 0x30018001, 0x0362D093) not in data[data.index(sync):]):
        raise TimingError('Bitstream device identity mismatch')
