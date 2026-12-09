"""Conventional XC7 linking; never run synthesis on component netlists."""
from collections import Counter
from copy import deepcopy
import csv
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


here = Path(__file__).parent
component = module('component', here/'component-netlist.py')
bundle = module('bundle', here/'implementation-bundle.py')
require = component.require
load = component.load
write = bundle.write
PART = 'xc7a35tcpg236-1'
PROFILE = 'xc7-ooc-no-iopad-no-clkbuf-v2'
IDENTIFIER = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
# Exact primitive directions and widths, not untrusted netlist declarations.
PRIMITIVES = {'FDRE': ('C CE D R', 'Q'), 'FDSE': ('C CE D S', 'Q'), 'INV': ('I', 'O'),
              'CARRY4': ('CI CYINIT DI:4 S:4', 'CO:4 O:4'),
              'MUXF7': ('I0 I1 S', 'O'), 'MUXF8': ('I0 I1 S', 'O'),
              **{f'LUT{i}': (' '.join(f'I{j}' for j in range(i)), 'O') for i in range(1, 7)}}
INFRA = {'IBUF': ('I', 'O'), 'OBUF': ('I', 'O'), 'BUFG': ('I', 'O')}
# Physical ownership is never imported from independently synthesized logic.
ATTRIBUTES = {'src', 'hdlname', 'module_not_derived', 'DONT_TOUCH', 'keep', 'init', 'unused_bits', 'always_ff', 'always_comb', 'force_downto'}


def signature(typ, primitives):
    return {p.split(':')[0]: (direction, int(p.split(':')[1]) if ':' in p else 1)
            for direction, pins in zip(('input', 'output'), primitives[typ]) for p in pins.split()}


def graph(top, primitives):
    drivers = {}; sinks = set()
    def drive(bit, owner):
        require(type(bit) is int and bit >= 2 and bit not in drivers, f'conflicting/constant driver: {owner} on {bit}')
        drivers[bit] = owner
    def consume(bit):
        require((type(bit) is int and bit >= 2) or bit in ('0', '1'), f'undefined or invalid signal: {bit}')
        if type(bit) is int:
            sinks.add(bit)
    for name, port in top['ports'].items():
        require(port['direction'] in ('input', 'output'), 'unsupported port direction')
        for bit in port['bits']:
            if port['direction'] == 'input':
                drive(bit, name)
            else:
                consume(bit)
    for name, cell in top['cells'].items():
        require(cell['type'] in primitives, f'unresolved or forbidden primitive: {name}')
        expected = signature(cell['type'], primitives)
        actual = {p: (cell['port_directions'].get(p), len(bits)) for p, bits in cell['connections'].items()}
        require(actual == expected and set(cell['port_directions']) == set(expected), f'primitive ABI mismatch: {name}')
        for pin, bits in cell['connections'].items():
            for bit in bits:
                if expected[pin][0] == 'output':
                    drive(bit, f'{name}.{pin}')
                else:
                    consume(bit)
    require(sinks <= drivers.keys(), f'unresolved drivers: {sorted(sinks - drivers.keys())}')


def wiring(m, xdc, package_pins):
    require(m['version'] == 1 and m['status'] == 'logical-unbound' and m['backend'] == 'openxc7' and m['part'] == PART, 'unsupported machine/device')
    require(set(m) == {'version','status','top','bindings','topPorts','portOrder','views','references','pins','clocks','resetPins','nets','instances','backend','links','pinBindings','qualification','part','sources','netlists','placementIntent'}, 'unexpected ownership or integration claims')
    require(not m['resetPins'] and len(m['clocks']) == 1 and not m['netlists'], 'unsupported clock/reset/netlist integration')
    domain, clock = next(iter(m['clocks'].items()))
    require(clock['edge'] == 'rising' and clock['reset'] is None and clock['rateHz'] > 0, 'unsupported clock contract')
    require(m['placementIntent']['machine'] == {'groups': {}} and all(v == {'placement': {'groups': {}}, 'placementRoles': {}} for v in m['placementIntent']['components'].values()), 'unsupported physical/resource ownership claim')
    instances = m['instances']; bindings = m['bindings']; ports = m['topPorts']
    require(instances and set(instances) == set(bindings) == set(m['views']) == set(m['placementIntent']['components']), 'unresolved instance inventory')
    require(all(IDENTIFIER.fullmatch(n) for n in [m['top'], *instances, *ports, domain]) and not set(instances) & set(ports), 'namespace collision')
    require(set(m['portOrder']) == set(ports) and len(m['portOrder']) == len(ports), 'port ordering mismatch')
    expected_ports = {clock['port']: {'direction': 'input', 'width': 1}}
    def endpoint(ref):
        return ref['instance'], ref['port']
    def port(ref):
        i, p = ref
        return instances[i]['ports'][p]
    observed = {}; external_inputs = {}; pins = {}
    for name, binding in m['pinBindings'].items():
        ep = endpoint(binding['endpoint']); p = port(ep)
        i = instances[ep[0]]
        uart = i['identity'] == {'vendor':'anana','library':'uart','name':'uart-115200','version':'1'} and i['kind'] == 'integration' and i['integration'] == ['external','cdc']
        uart_pin = uart and binding['mode'] == 'external' and p['width'] == 1 and ((ep[1], name, p['direction'], p['protocol'], binding['pads']) in [('rx','RsRx','input','async-pin-v1',['RsRx']), ('tx','RsTx','output','registered-vector-v1',['RsTx'])])
        require(ep not in observed and ep not in external_inputs and name not in expected_ports and (uart_pin or (binding['mode'] == 'observation' and p['direction'] == 'output')), 'invalid pin ownership')
        (external_inputs if p['direction'] == 'input' else observed)[ep] = name
        require(len(binding['pads']) == p['width'], 'pin width mismatch')
        expected_ports[name] = {k: p[k] for k in ('direction', 'width')}
        for i, pad in enumerate(binding['pads']):
            pins[name if p['width'] == 1 else f'{name}[{i}]'] = pad
    require(ports == expected_ports, 'unresolved or extra machine port')
    nets = dict(ports); output_nets = dict(observed)
    for net in m['nets']:
        ep = endpoint(net['source']); name = net['name']
        require(ep not in output_nets and name not in nets and name not in instances and IDENTIFIER.fullmatch(name) and port(ep)['direction'] == 'output' and port(ep)['width'] == net['width'], 'net namespace or ownership collision')
        output_nets[ep] = name; nets[name] = {'width': net['width']}
    inputs = dict(external_inputs); launches = set()
    for link in m['links'].values():
        src, dst = endpoint(link['from']), endpoint(link['to'])
        a, b = port(src), port(dst)
        require(a['direction'] == 'output' and b['direction'] == 'input' and all(a[k] == b[k] for k in ('width','protocol','initialization')) and dst not in inputs and src not in launches, 'invalid link driver or ownership')
        inputs[dst] = output_nets[src]; launches.add(src)
    require(set(output_nets) == {(i,p) for i,v in instances.items() for p,q in v['ports'].items() if q['direction'] == 'output'}, 'unresolved output')
    require(set(inputs) == {(i,p) for i,v in instances.items() for p,q in v['ports'].items() if q['direction'] == 'input'}, 'unresolved input')
    expected_pins = set(pins) | {clock['port']}
    rows = list(csv.DictReader(package_pins.splitlines()))
    valid_pins = {row['pin'] for row in rows if re.fullmatch(r'IOB_X\d+Y\d+', row['site'])}
    require(len(m['pins']) == len(expected_pins) and {p['port'] for p in m['pins']} == expected_pins and len({p['packagePin'] for p in m['pins']}) == len(expected_pins) and len({p['pad'] for p in m['pins']}) == len(expected_pins), 'pin collision or missing pin')
    lines = []
    for p in m['pins']:
        name = p['port']; pin = p['packagePin']
        require(pin in valid_pins and p['ioStandard'] == 'LVCMOS33' and (name == clock['port'] or pins[name] == p['pad']), 'invalid package pin or ownership')
        if name == clock['port']:
            require(pin == 'W5', 'unsupported Basys 3 clock pin')
        if name in ('RsRx','RsTx'):
            require(pin == {'RsRx':'B18','RsTx':'A18'}[name], 'incorrect Basys 3 UART pin')
        selector = '{'+name+'}' if '[' in name else name
        lines.extend([f'set_property PACKAGE_PIN {pin} [get_ports {selector}]', f'set_property IOSTANDARD LVCMOS33 [get_ports {selector}]'])
    actual = xdc.splitlines()
    require(actual[:-1] == lines, 'constraint projection mismatch')
    match = re.fullmatch(r'create_clock -period ([0-9.]+) -name (\w+) \[get_ports (\w+)\]', actual[-1])
    require(match and match.group(2, 3) == (domain, clock['port']) and abs(float(match[1])-1e9/clock['rateHz']) < 1e-6, 'clock constraint mismatch')
    return nets, output_nets | inputs, clock


def link(m, xdc, package_pins, specs):
    nets, endpoints, clock = wiring(m, xdc, package_pins)
    require(set(specs) == set(m['instances']), 'missing or extra component artifact')
    top = {'attributes': {'top': '1'}, 'ports': {}, 'cells': {}, 'netnames': {}}
    next_bit = 2
    def allocate(width):
        nonlocal next_bit
        bits = list(range(next_bit, next_bit+width)); next_bit += width
        return bits
    def net(name, bits, attrs=None):
        require(name not in top['netnames'] and name not in top['cells'], f'net namespace collision: {name}')
        top['netnames'][name] = {'hide_name': 0, 'bits': bits, 'attributes': attrs or {}}
    def cell(name, typ, connections):
        require(name not in top['cells'] and name not in top['netnames'], f'cell namespace collision: {name}')
        top['cells'][name] = {'hide_name': 0, 'type': typ, 'parameters': {}, 'attributes': {}, 'port_directions': {p:d for p,(d,_) in signature(typ, INFRA).items()}, 'connections': connections}
    signals = {}
    for name, p in nets.items():
        bits = allocate(p['width']); signals[name] = bits
        if name not in m['topPorts']:
            net(name, bits); continue
        pad = allocate(p['width']); net(name, pad); net('machine.fabric.'+name, bits)
        top['ports'][name] = {'direction': p['direction'], 'bits': pad}
        if p['direction'] == 'input':
            if name == clock['port']:
                ib = allocate(1); net('machine.clock.input', ib)
                cell('machine.ibuf', 'IBUF', {'I': pad, 'O': ib}); cell('machine.bufg', 'BUFG', {'I': ib, 'O': bits})
            else:
                for j,(a,b) in enumerate(zip(pad,bits)):
                    cell(f'machine.ibuf.{name}.{j}', 'IBUF', {'I':[a], 'O':[b]})
        else:
            for i, (a,b) in enumerate(zip(bits,pad)):
                cell(f'machine.obuf.{name}.{i}', 'OBUF', {'I':[a], 'O':[b]})
    evidence = {}; totals = Counter()
    for name, i in sorted(m['instances'].items()):
        request_path, artifact = map(Path, specs[name]); request = load(request_path)
        view = m['views'][name]
        require(view == i['selectedView'] | {'component': i['component'], 'identity': i['identity']}, 'selected view mismatch')
        require(request['schema'] == 1 and (request['synthesis'] == PROFILE or component.uart_profile(request)) and request['part'] == m['part'] and request['backend'] == m['backend'] and request['viewName'] == i['view'], 'incompatible component profile or device')
        require(all(request[k] == i[k] for k in ('identity','ports','registers')) and all(request[k] == view[k] for k in ('top','sources','parameters')) and request['sourceFormat'] == view['format'], 'component identity or interface mismatch')
        uart_transport = component.uart_profile(request) and request['identity']['name'] == 'uart-115200'
        require((i['kind'] == 'integration' and i['integration'] == ['external','cdc'] if uart_transport else i['kind'] == 'logic' and not i['integration']) and i['clockInteraction'] is None and len(request['clocks']) == 1, 'unsupported component integration')
        local, c = next(iter(request['clocks'].items()))
        require(i['clocks'] == {local: next(iter(m['clocks']))} and c['rateHz'] == clock['rateHz'] and c['edge'] == 'rising' and c['reset']['kind'] == 'none', 'component clock mismatch')
        expected = {c['port']: clock['port']} | {p: endpoints[name,p] for p in i['ports']}
        require(m['bindings'][name] == expected, 'unresolved or inconsistent generated bindings')
        receipt = component.verify(request, artifact)
        original = load(artifact/'netlist.json')['modules'][request['top']]
        graph(original, PRIMITIVES)
        counts = Counter(c['type'] for c in original['cells'].values())
        require(dict(counts) == receipt['resources'], 'invalid component resource claim')
        totals.update(counts)
        remap = {}
        for p, v in original['ports'].items():
            remap.update(zip(v['bits'], signals[expected[p]]))
        def translate(bits):
            result = []
            for b in bits:
                if type(b) is int:
                    if b not in remap:
                        remap[b] = allocate(1)[0]
                    result.append(remap[b])
                else:
                    require(b in ('0','1'), 'undefined component bit'); result.append(b)
            return result
        for n, v in sorted(original['netnames'].items()):
            require(set(v.get('attributes', {})) <= ATTRIBUTES, f'unsupported net ownership claim: {n}')
            # The GHDL/PipelineC view retains unused intermediate aliases
            # containing don't-care bits after mapping. Never translate them
            # into functional constants or discard an ABI register/port.
            if component.uart_profile(request) and any(b in ('x','z') for b in v['bits']):
                require(not any(set(v['bits']) == set(bits) for bits in receipt['registerBindings'].values())
                        and n not in original['ports'] and 'init' not in v['attributes'], 'undefined ABI state or port')
                continue
            net(f'{name}.{n}', translate(v['bits']), v.get('attributes'))
        for n, v in sorted(original['cells'].items()):
            key = f'{name}.{n}'
            require(key not in top['cells'] and key not in top['netnames'] and set(v['attributes']) <= ATTRIBUTES, f'cell namespace or ownership collision: {key}')
            v = deepcopy(v); v['connections'] = {p: translate(bs) for p, bs in v['connections'].items()}
            top['cells'][key] = v
        evidence[name] = {'identity': i['identity'], 'artifact': str(artifact), 'requestSha256': bundle.sha(request_path), 'receiptSha256': bundle.sha(artifact/'receipt.json'), 'netlistSha256': receipt['netlistSha256'], 'resources': dict(counts), 'registerBindings': {r: translate(bs) for r,bs in receipt['registerBindings'].items()}, 'cells': sorted(f'{name}.{n}' for n in original['cells'])}
    graph(top, PRIMITIVES | INFRA)
    # Conservative independent charges (INV and carry logic cannot be free).
    require(sum(totals[f'LUT{i}'] for i in range(1,7))+totals['INV']+4*totals['CARRY4'] <= 20800 and totals['FDRE'] + totals['FDSE'] <= 41600 and totals['CARRY4'] <= 5200 and totals['MUXF7'] <= 10400 and totals['MUXF8'] <= 5200, 'XC7A35T resource contract exceeded')
    return top, evidence


def wrapper(m):
    # Reproduce the exact generated RTL projection, including effective params.
    h = lambda n: '\\'+n+' '
    w = lambda n: f'[{n-1}:0] ' if n > 1 else ''
    lines = [f"module {h(m['top'])}(", ',\n'.join(f"  {m['topPorts'][n]['direction']} wire {w(m['topPorts'][n]['width'])}{h(n)}" for n in m['portOrder']), ');']
    lines += [f"  wire {w(n['width'])}{h(n['name'])};" for n in m['nets']]
    for name, view in sorted(m['views'].items()):
        ps = ', '.join(f'.{h(n)}({component.literal(v) if type(v) is not bool else "1\'b"+str(int(v))})' for n,v in sorted(view['parameters'].items()))
        params = f'#({ps}) ' if ps else ''
        ports = ', '.join(f'.{h(n)}({h(v)})' for n,v in sorted(m['bindings'][name].items()))
        lines.append(f"  {h(view['top'])}{params}{h(name)}({ports});")
    return '\n'.join(lines+['endmodule', ''])


def main(spec_path, integration, xdc, rtl, package_pins, receipt_path, out, cells_sim):
    start = time.monotonic(); spec = load(spec_path); m = load(integration)
    xdc_text = xdc.read_text(); pin_text = package_pins.read_text()
    require(wrapper(m) == rtl.read_text(), 'generated wrapper differs from bindings')
    if spec['mode'] == 'linked':
        top, evidence = link(m, xdc_text, pin_text, spec['components'])
        write(Path('top.json'), {'creator': 'ANANA conventional component linker v1', 'modules': {'top': top}})
        commands = f'read_verilog -lib {cells_sim}; read_json top.json; hierarchy -check -top top; check -assert'
    else:
        require(spec['mode'] == 'monolithic-control', 'unknown implementation mode')
        wiring(m, xdc_text, pin_text)
        sources = ' '.join(spec['sources'])
        commands = f'read_verilog -sv {sources} {rtl}; synth_xilinx -flatten -abc9 -family xc7 -top {m["top"]}; rename {m["top"]} top; check -assert; write_json top.json'
        evidence = {}
    with Path('map.log').open('w') as log:
        subprocess.run(['yosys','-Q','-T','-p',commands], stdout=log, stderr=subprocess.STDOUT, check=True)
    out.mkdir()
    for src, dest in [(Path('top.json'),'netlist.json'), (integration,'integration.json'), (xdc,'integration.xdc'), (rtl,'integration.v'), (package_pins,'package_pins.csv')]:
        shutil.copyfile(src, out/dest)
    # The compatibility router translates clocks.py to XDC itself.
    # Retain the full generated XDC, but do not constrain a clock twice.
    (out/'pins.xdc').write_text('\n'.join(xdc_text.splitlines()[:-1])+'\n')
    clocks = {v['port']: v['rateHz']/1e6 for v in m['clocks'].values()}
    write(out/'clocks.json', {'unit':'MHz','clocks':clocks})
    (out/'clocks.py').write_text(''.join(f'ctx.addClock({name!r}, {rate})\n' for name,rate in clocks.items()))
    (out/'reports').mkdir(); shutil.copyfile('map.log', out/'reports/map.log')
    write(out/'link-receipt.json', {'schema':1,'strategy':spec['mode'],'physicalPreservation':False,'components':evidence,'integrationSha256':bundle.sha(integration),'netlistSha256':bundle.sha(out/'netlist.json')})
    manifest = load(receipt_path)
    manifest['inputs'] = {'integration': {'manifestSha256': bundle.sha(integration), 'wrapperSha256':bundle.sha(rtl)}, 'constraints': {'generatedXdcSha256': bundle.sha(xdc), 'pinsSha256': bundle.sha(out/'pins.xdc'), 'clocksSha256': bundle.sha(out/'clocks.py')}, 'strategy': spec['mode'], 'components': evidence}
    write(out/'input-receipt.json', manifest)
    manifest.update(status='succeeded', artifacts=list(bundle.inventory(out).values()))
    write(out/'stage-manifest.json',manifest)
    print(f'{spec["mode"]} map/link wall seconds: {time.monotonic()-start:.3f}')


if __name__ == '__main__':
    main(*map(Path, sys.argv[1:]))
