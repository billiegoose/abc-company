"""Build and verify a narrow, registered, single-clock XC7 component view."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_text())


def write(path, data):
    path.write_text(json.dumps(data, sort_keys=True, indent=2) + '\n')


def yosys(commands, plugin=False):
    script = Path('component.ys')
    script.write_text('\n'.join(commands) + '\n')
    subprocess.run(['yosys', '-Q', '-T', *(['-m', os.environ['COMPONENT_GHDL_PLUGIN']] if plugin else []), '-s', str(script)], check=True)


def interface(module, request):
    clock, = request['clocks'].values()
    expected = {clock['port']: ('input', 1)} | {
        name: (p['direction'], p['width']) for name, p in request['ports'].items()}
    actual = {name: (p['direction'], len(p['bits'])) for name, p in module['ports'].items()}
    require(actual == expected, f'port ABI mismatch: {actual} != {expected}')
    return module['ports'][clock['port']]['bits']


def register_bits(module, register, request):
    """Resolve a declared name, never infer identity from width or a port."""
    name = register['name']
    nets = module['netnames']
    if name in nets:
        bits = tuple(nets[name]['bits'])
    else:
        # GHDL preserves source register leaf names in Yosys hdlname.
        # Accept only a unique hierarchical source name, not an arbitrary
        # width-compatible wire or a compiler-generated numeric net ID.
        candidates = [tuple(n['bits']) for n in nets.values()
                      if request['sourceFormat'] == 'pipelinec'
                      and n.get('attributes', {}).get('hdlname', '').split()[-1:] == [name]]
        require(len(candidates) == 1, f'{name}: missing or ambiguous declared register net')
        bits = candidates[0]
    require(len(bits) == register['width'] and len(set(bits)) == len(bits)
            and all(type(bit) is int for bit in bits), f'{name}: invalid register width or bits')
    return bits


def uart_profile(request):
    identity = request['identity']
    return (request['synthesis'] == 'xc7-ooc-uart-stateful-v1'
            and identity['vendor'] == 'anana' and identity['library'] == 'uart'
            and identity['version'] == '1' and identity['name'] in ('uart-115200', 'echo-policy'))


def button_profile(request):
    return (request['synthesis'] == 'xc7-ooc-button-stateful-v1'
            and request['identity'] == {'vendor': 'anana', 'library': 'button',
                                        'name': 'button-events', 'version': '1'})


def stateful_profile(request):
    return uart_profile(request) or button_profile(request)


def validate_registers(module, request, mapped=False):
    """Prove a disjoint, exhaustive binding from ABI state to actual FFs."""
    clock = interface(module, request)
    clock_name, = request['clocks']
    cells = list(module['cells'].values())
    ff_type = 'FDRE' if mapped else '$dff'
    stateful = stateful_profile(request)
    sequential = [c for c in cells if c['type'] == ff_type or (mapped and stateful and c['type'] == 'FDSE')]
    drivers = {}
    initial = {}
    for cell in sequential:
        conn = cell['connections']
        params = cell['parameters']
        require(conn['C' if mapped else 'CLK'] == clock, 'register clock mismatch')
        if mapped:
            control = 'S' if cell['type'] == 'FDSE' else 'R'
            if stateful:
                require(set(params) == {'INIT'} and params['INIT'] in ('0', '1')
                        and all(len(conn[k]) == 1 and (type(conn[k][0]) is int or conn[k][0] in ('0','1')) for k in ('CE', control)), 'invalid UART register control')
            else:
                require(conn['CE'] == ['1'] and conn['R'] == ['0']
                        and params.get('IS_C_INVERTED', '0') in ('0', '00000000000000000000000000000000'), 'mapped register control mismatch')
            require(len(conn['Q']) == len(conn['D']) == 1, 'invalid FDRE width')
            initial[conn['Q'][0]] = params.get('INIT')
        else:
            require(int(params['CLK_POLARITY'], 2) == 1
                    and int(params['WIDTH'], 2) == len(conn['Q']) == len(conn['D']), 'invalid register clock polarity or width')
        for bit, data in zip(conn['Q'], conn['D']):
            require(type(bit) is int and bit not in drivers, 'aliased sequential state drivers')
            drivers[bit] = (cell, data)
    if not mapped:
        # Yosys may put init on an alias, including a GHDL-generated wire.
        # Resolve bitwise, rejecting conflicting initializations on aliases.
        for net in module['netnames'].values():
            value = net.get('attributes', {}).get('init')
            if value is None:
                continue
            require(len(value) == len(net['bits']), 'invalid net initialization width')
            for bit, init in zip(net['bits'], reversed(value)):
                if bit in drivers:
                    require(bit not in initial or initial[bit] == init, 'conflicting register initialization')
                    initial[bit] = init
    bindings = {}
    claimed = set()
    for reg in request['registers']:
        name = reg['name']
        bits = register_bits(module, reg, request)
        require(name not in bindings and not claimed.intersection(bits), f'{name}: aliased declared registers')
        require(set(bits) <= drivers.keys(), f'{name}: declared register not driven by sequential state')
        if not mapped:
            require(tuple(drivers[bits[0]][0]['connections']['Q']) == bits, f'{name}: declared register is not one complete DFF')
        init = reg['initialization']
        require(reg['clock'] == clock_name and init['kind'] == 'power-up'
                and len(init['bits']) == len(bits) and all(v in '01' for v in init['bits'])
                and all(initial.get(bit) == v for bit, v in zip(bits, reversed(init['bits']))), f'{name}: register clock or initialization mismatch')
        bindings[name] = bits
        claimed.update(bits)
    require(claimed == drivers.keys(), 'undeclared or missing sequential state')
    # Check all primary bits for aliases, including two distinct outputs
    # driven by the same actual state, or an input aliased to a clock/output.
    primary = [bit for p in module['ports'].values() for bit in p['bits']]
    require(all(type(b) is int for b in primary) and len(primary) == len(set(primary)), 'aliased or constant primary ports')
    bound = set()
    regs = {r['name']: r for r in request['registers']}
    for name, port in request['ports'].items():
        reg = port['register']
        require(reg in bindings and reg not in bound and all(regs[reg][k] == port[k] for k in ('width', 'clock', 'initialization')), f'{name}: invalid or shared register binding')
        bound.add(reg)
        bits = tuple(module['ports'][name]['bits'])
        q = bindings[reg]
        if port['direction'] == 'input':
            require(tuple(drivers[b][1] for b in q) == bits, f'{name}: no direct capture by declared register')
            if mapped and stateful:
                require(all(drivers[b][0]['connections']['CE'] == ['1'] and drivers[b][0]['connections']['S' if drivers[b][0]['type'] == 'FDSE' else 'R'] == ['0'] for b in q), f'{name}: conditional input capture')
            allowed = {id(drivers[b][0]) for b in q}
            for cell in cells:
                for pin, nets in cell['connections'].items():
                    if cell['port_directions'][pin] == 'input' and set(bits).intersection(nets):
                        require(id(cell) in allowed and pin == 'D', f'{name}: bypasses declared capture')
            require(sum(c['connections']['D'].count(b) for c in sequential for b in bits) == len(bits), f'{name}: ambiguous capture')
        else:
            require(port['direction'] == 'output' and q == bits, f'{name}: not driven by declared launch register')
    if button_profile(request) or (stateful and request['identity']['name'] == 'uart-115200'):
        first, second = ('sync_meta', 'sync_value') if button_profile(request) else ('meta', 'sync')
        meta, = bindings[first]; sync, = bindings[second]
        require(drivers[sync][1] == meta, 'CDC synchronizer second stage not directly captured')
        sinks = [(c,p) for c in cells for p,bits in c['connections'].items()
                 if c['port_directions'][p] == 'input' and meta in bits]
        require(len(sinks) == 1 and sinks[0][0] is drivers[sync][0] and sinks[0][1] == 'D', 'CDC synchronizer first stage bypass')
        if mapped:
            c = drivers[sync][0]; conn = c['connections']
            require(conn['CE'] == ['1'] and conn['S' if c['type'] == 'FDSE' else 'R'] == ['0'], 'CDC synchronizer conditional capture')
    return {name: list(bits) for name, bits in sorted(bindings.items())}


def validate_structure(module, request):
    """Check the flattened, unmapped design before technology mapping."""
    require(all(c['type'] in ('$dff', '$not', '$add', '$sub', '$and', '$or', '$xor', '$mux', '$eq', '$ne', '$lt', '$le', '$gt', '$ge', '$logic_not', '$logic_and', '$logic_or', '$reduce_or', '$reduce_and', '$reduce_xor') for c in module['cells'].values()), 'unsupported state, global primitive or unresolved cell')
    return validate_registers(module, request)


def validate_mapped(module, request):
    allowed = {'FDRE', 'INV', 'CARRY4', 'MUXF7', 'MUXF8', 'LUT1', 'LUT2', 'LUT3', 'LUT4', 'LUT5', 'LUT6'}
    if stateful_profile(request): allowed.add('FDSE')
    require(all(c['type'] in allowed for c in module['cells'].values()), 'unsupported mapped primitive')
    return validate_registers(module, request, mapped=True)


def literal(value):
    if isinstance(value, bool):
        return '1' if value else '0'
    require(isinstance(value, int), 'only integer/boolean RTL parameter overrides supported')
    return str(value)


def elaborate(request, source, out):
    require(request['backend'] == 'openxc7' and request['format'] == 'yosys-json', 'unsupported backend view')
    for item in request['sourceHashes']:
        require(digest(source / item['path']) == item['sha256'], 'source digest mismatch')
    paths = [source / p for p in request['sources']]
    top = request['top']
    require(all(re.fullmatch(r'[A-Za-z0-9_./-]+', str(p)) for p in paths), 'unsafe source path')
    plugin = request['sourceFormat'] == 'pipelinec'
    if plugin:
        # The ordered final Python source is the explicit standalone entry.
        subprocess.run(['pipelinec-python', str(Path(request['compiler']['pipelinec']) / 'src/pipelinec'), str(paths[-1]), '--part', request['part'], '--comb', '--no_synth', '--jobs', '1', '--out_dir', str(Path.cwd() / 'rtl')], check=True)
        rtl = Path('rtl').resolve()
        files = [Path(f) for f in (rtl / 'vhdl_files.txt').read_text().split()]
        files = [(rtl/f).resolve() for f in files]
        require(files and len(set(files)) == len(files) and all(f.is_relative_to(rtl) and f.suffix == '.vhd' and f.is_file() for f in files), 'invalid generated RTL list')
        clock, = request['clocks'].values()
        native_clock = 'clk_' + str(clock['rateHz'] / 1e6).replace('.', 'p')
        commands = ['ghdl --std=08 -frelaxed ' + ' '.join(str(f) for f in files) + ' -e top', 'cd top', f'rename {native_clock} {clock["port"]}', 'cd ..', f'rename top {top}']
    else:
        mode = '-sv ' if request['sourceFormat'] == 'systemverilog' else ''
        commands = [f'read_verilog {mode}{p}' for p in paths]
        for key, value in request['parameters'].items():
            commands.append(f'chparam -set {key} {literal(value)} {top}')
    # Check unresolved hierarchy before flattening; keep named initialized regs.
    commands += [f'hierarchy -check -top {top}', 'proc', 'flatten', 'delete t:$scopeinfo', 'opt_expr', 'opt_clean', 'check -assert', 'write_json coarse.json']
    yosys(commands, plugin)
    bindings = validate_structure(load(Path('coarse.json'))['modules'][top], request)
    out.mkdir()
    coarse = out / 'coarse.json'
    coarse.write_bytes(Path('coarse.json').read_bytes())
    write(out / 'receipt.json', {'request': request, 'coarseSha256': digest(coarse), 'registerBindings': bindings})


def map_component(request, elaboration, out):
    top = request['top']
    receipt = load(elaboration / 'receipt.json')
    coarse = elaboration / 'coarse.json'
    require(receipt['request'] == request and receipt['coarseSha256'] == digest(coarse), 'elaboration receipt mismatch')
    require(validate_structure(load(coarse)['modules'][top], request) == receipt['registerBindings'], 'elaboration register binding mismatch')
    Path('coarse.json').write_bytes(coarse.read_bytes())
    yosys(['read_json coarse.json', f'synth_xilinx -flatten -abc9 -family xc7 -top {top} -noiopad -noclkbuf' + (' -nosrl' if stateful_profile(request) else ''), 'check -assert', 'write_json mapped.json'])
    mapped = load(Path('mapped.json'))['modules'][top]
    bindings = validate_mapped(mapped, request)
    types = [c['type'] for c in mapped['cells'].values()]
    out.mkdir()
    netlist = out / 'netlist.json'
    netlist.write_bytes(Path('mapped.json').read_bytes())
    write(out / 'receipt.json', {'request': request, 'netlistSha256': digest(netlist), 'coarseSha256': digest(coarse), 'registerBindings': bindings, 'resources': {t: types.count(t) for t in sorted(set(types))}})


def verify(request, artifact):
    receipt = load(artifact / 'receipt.json')
    require(receipt['request'] == request, 'component request/backend/interface mismatch')
    require(receipt['netlistSha256'] == digest(artifact / 'netlist.json'), 'netlist digest mismatch')
    require(request['backend'] == 'openxc7' and request['format'] == 'yosys-json', 'unsupported backend view')
    require(validate_mapped(load(artifact / 'netlist.json')['modules'][request['top']], request) == receipt['registerBindings'], 'mapped register binding mismatch')
    return receipt


if __name__ == '__main__':
    mode, request, *args = sys.argv[1:]
    if mode == 'elaborate':
        elaborate(load(Path(request)), *map(Path, args))
    elif mode == 'map':
        map_component(load(Path(request)), *map(Path, args))
    elif mode == 'verify':
        verify(load(Path(request)), *map(Path, args))
    else:
        raise ValueError('unknown component operation')
