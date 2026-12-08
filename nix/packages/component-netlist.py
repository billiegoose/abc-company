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


def validate_structure(module, request):
    """Check the flattened, unmapped design before technology mapping."""
    clock = interface(module, request)
    cells = list(module['cells'].values())
    sequential = [c for c in cells if c['type'] == '$dff']
    require(all(c['connections']['CLK'] == clock and int(c['parameters']['CLK_POLARITY'], 2) == 1 for c in sequential), 'unsupported clock')
    require(all(c['type'] in ('$dff', '$not', '$add', '$sub', '$and', '$or', '$xor', '$mux', '$eq', '$ne', '$lt', '$le', '$gt', '$ge', '$logic_not', '$logic_and', '$logic_or', '$reduce_or', '$reduce_and', '$reduce_xor') for c in cells), 'unsupported state, global primitive or unresolved cell')
    require(sum(len(c['connections']['Q']) for c in sequential) == sum(r['width'] for r in request['registers']), 'undeclared or missing sequential state')
    for p in request['ports'].values():
        require(p['register'] in {r['name'] for r in request['registers'] if r['width'] == p['width'] and r['clock'] == p['clock'] and r['initialization'] == p['initialization']}, 'invalid register binding')
    for name, port in request['ports'].items():
        bits = module['ports'][name]['bits']
        if port['direction'] == 'input':
            require(any(c['connections']['D'] == bits for c in sequential), f'{name} has no direct capture register')
            require(sum(c['connections']['D'].count(b) for c in sequential for b in bits) == len(bits), f'{name} has ambiguous capture')
            for c in cells:
                for pin, nets in c['connections'].items():
                    if c['port_directions'][pin] == 'input' and set(bits) & set(nets):
                        require(c['type'] == '$dff' and pin == 'D' and nets == bits, f'{name} bypasses capture')
            q = next(c['connections']['Q'] for c in sequential if c['connections']['D'] == bits)
        else:
            require(any(c['connections']['Q'] == bits for c in sequential), f'{name} is not registered')
            q = bits
        init = port['initialization']
        require(init['kind'] == 'power-up' and any(n['bits'] == q and n.get('attributes', {}).get('init') == init['bits'] for n in module['netnames'].values()), f'{name} initialization mismatch')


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
    validate_structure(load(Path('coarse.json'))['modules'][top], request)
    out.mkdir()
    coarse = out / 'coarse.json'
    coarse.write_bytes(Path('coarse.json').read_bytes())
    write(out / 'receipt.json', {'request': request, 'coarseSha256': digest(coarse)})


def map_component(request, elaboration, out):
    top = request['top']
    receipt = load(elaboration / 'receipt.json')
    coarse = elaboration / 'coarse.json'
    require(receipt['request'] == request and receipt['coarseSha256'] == digest(coarse), 'elaboration receipt mismatch')
    validate_structure(load(coarse)['modules'][top], request)
    Path('coarse.json').write_bytes(coarse.read_bytes())
    yosys(['read_json coarse.json', f'synth_xilinx -flatten -abc9 -family xc7 -top {top} -noiopad -noclkbuf', 'check -assert', 'write_json mapped.json'])
    mapped = load(Path('mapped.json'))['modules'][top]
    clock = interface(mapped, request)
    types = [c['type'] for c in mapped['cells'].values()]
    require(all(not t.startswith(('$', 'IBUF', 'OBUF', 'IOBUF', 'BUFG', 'BUFH', 'BUFR', 'MMCME', 'PLLE')) for t in types), 'unsupported mapped cell or device boundary')
    require(all(t in {'FDRE', 'INV', 'CARRY4', 'MUXF7', 'MUXF8', 'LUT1', 'LUT2', 'LUT3', 'LUT4', 'LUT5', 'LUT6'} for t in types), 'unsupported mapped primitive')
    require(all(c['connections']['C'] == clock and c['connections']['CE'] == ['1'] and c['connections']['R'] == ['0'] for c in mapped['cells'].values() if c['type'] == 'FDRE'), 'mapped clock or control mismatch')
    out.mkdir()
    netlist = out / 'netlist.json'
    netlist.write_bytes(Path('mapped.json').read_bytes())
    write(out / 'receipt.json', {'request': request, 'netlistSha256': digest(netlist), 'coarseSha256': digest(coarse), 'resources': {t: types.count(t) for t in sorted(set(types))}})


def verify(request, artifact):
    receipt = load(artifact / 'receipt.json')
    require(receipt['request'] == request, 'component request/backend/interface mismatch')
    require(receipt['netlistSha256'] == digest(artifact / 'netlist.json'), 'netlist digest mismatch')
    require(request['backend'] == 'openxc7' and request['format'] == 'yosys-json', 'unsupported backend view')
    interface(load(artifact / 'netlist.json')['modules'][request['top']], request)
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
