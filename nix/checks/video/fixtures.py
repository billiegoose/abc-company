"""Make bounded simulation fixtures from the *actual* coarse/mapped JSON.

Only initial state is changed, never combinational logic, register inputs,
clocks, enables, primitive types or the component artifacts. Every seeded bit
must correspond to a unique pixel-clock register Q. Diagnostic aliases are
compacted after their initial values have been collected.
"""
import copy
import hashlib
import json
from pathlib import Path
import sys

# Each fixture runs real consecutive transitions, rather than forcing the
# counters on every edge. All fixtures run concurrently in one simulation.
CASES = [
    ('active_end', 2196, 1079, 12),
    ('vs_begin', 2196, 1083, 12),
    ('vs_end', 2196, 1088, 12),
    ('frame_wrap', 2196, 1124, 12),
    ('both_sync', 2005, 1084, 52),
    ('lower_left', 0, 1075, 36),
    ('lower_right', 1886, 1075, 38),
    ('lower_center', 953, 1060, 16),
    ('side_left', 0, 540, 24),
    ('side_right', 1896, 540, 24),
    ('center', 948, 540, 32),
    ('active_blank', 1914, 1079, 16),
    ('upper_center', 953, 0, 16),
    ('vertical_corner', 0, 1050, 12),
    ('near_bottom', 0, 1074, 36),
]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_module(directory, top, mode):
    receipt = json.loads((directory / 'receipt.json').read_text())
    path = directory / f'{mode}.json'
    require(receipt['request']['top'] == top and digest(path) == receipt['sha256'][path.name], f'{top}: artifact identity mismatch')
    return json.loads(path.read_text())['modules'][top]


def fixture(original, mode, seeds):
    module = copy.deepcopy(original)
    clk = module['ports']['clk']['bits']
    q = {}
    for name, cell in module['cells'].items():
        for index, bit in enumerate(cell['connections'].get('Q', [])):
            q.setdefault(bit, []).append((name, index))
    initial = {}
    for net in module['netnames'].values():
        if 'init' in net.get('attributes', {}):
            for bit, value in zip(net['bits'], reversed(net['attributes']['init'])):
                if value in '01':
                    require(initial.setdefault(bit, value) == value, 'conflicting initial state')
    seeded = set()
    for suffix, width, value in seeds:
        hits = [n for n in module['netnames'] if n.endswith('.' + suffix)]
        require(len(hits) == 1, f'ambiguous state register: {suffix}: {hits}')
        bits = module['netnames'][hits[0]]['bits']
        require(len(bits) == width and len(set(bits)) == width and 0 <= value < (1 << width), f'wrong state width: {suffix}')
        for index, bit in enumerate(bits):
            require(type(bit) is int and bit not in seeded and len(q.get(bit, [])) == 1, f'not a unique state Q: {suffix}[{index}]')
            seeded.add(bit)
            name, q_index = q[bit][0]
            cell = module['cells'][name]
            if mode == 'coarse':
                require(cell['type'] in ('$dff', '$dffe', '$sdff', '$sdffe', '$sdffce') and cell['connections']['CLK'] == clk and int(cell['parameters']['CLK_POLARITY'], 2) == 1, f'not a rising pixel register: {name}')
                require(bit in initial, f'missing original init: {name}')
                initial[bit] = str((value >> index) & 1)
            else:
                require(cell['type'] in ('FDRE', 'FDSE') and cell['connections']['C'] == clk and q_index == 0 and cell['parameters']['INIT'] in ('0','1'), f'not a mapped pixel register: {name}')
                cell['parameters']['INIT'] = str((value >> index) & 1)
    # Keep real ports and one canonical net per remaining signal bit. Preserve
    # all defined coarse initial values, including on output port registers.
    # This is only a simulation copy; no optimization or new logic is inserted.
    nets = {}
    covered = set()
    for name, port in module['ports'].items():
        bits = port['bits']
        attrs = {}
        if any(bit in initial for bit in bits):
            attrs['init'] = ''.join(initial.get(bit, 'x') for bit in reversed(bits))
        nets[name] = {'hide_name': 0, 'bits': bits, 'attributes': attrs}
        covered.update(bits)
    for cell in module['cells'].values():
        for bits in cell['connections'].values():
            for bit in bits:
                if type(bit) is int and bit not in covered:
                    attrs = {'init': initial[bit]} if bit in initial else {}
                    nets[f'fixture_net_{bit}'] = {'hide_name': 0, 'bits': [bit], 'attributes': attrs}
                    covered.add(bit)
    require(set(initial) <= covered, 'lost initialized state during compaction')
    module['netnames'] = nets
    # Mechanically prove that the fixture has exactly the original circuit,
    # ignoring only the intended INIT modifications on selected mapped Qs.
    require(module['ports'] == original['ports'] and module['cells'].keys() == original['cells'].keys(), 'fixture changed circuit inventory')
    for name, cell in module['cells'].items():
        old = original['cells'][name]
        if mode == 'mapped' and set(cell['connections'].get('Q', [])) & seeded:
            require({k:v for k,v in cell.items() if k != 'parameters'} == {k:v for k,v in old.items() if k != 'parameters'}, 'fixture changed mapped circuit')
            require({k:v for k,v in cell['parameters'].items() if k != 'INIT'} == {k:v for k,v in old['parameters'].items() if k != 'INIT'}, 'fixture changed non-init parameter')
        else:
            require(cell == old, 'fixture changed unseeded circuit')
    return module


def main(mode, bars, black, mouse, output, include):
    modules = {}
    originals = {top: read_module(directory, top, mode) for top, directory in [('video_bars', bars), ('video_black', black), ('mouse_video', mouse)]}
    for top, original in originals.items():
        modules[top] = fixture(original, mode, [])
    instances = []
    for case, x, y, count in CASES:
        for top in ('video_bars', 'video_black'):
            modules[f'{top}_{case}'] = fixture(originals[top], mode, [('h_cntr',12,x),('v_cntr',11,y)])
        instances.append(f'`VIDEO_CASE({case},{x},{y},{count},{len(instances)})')
    # A completed initialization is the only acceleration of the mouse
    # protocol. Actual pin waveforms still exercise synchronizers, framing,
    # parity, packet assembly, movement, buttons and cursor pipeline.
    modules['mouse_video_stream'] = fixture(originals['mouse_video'], mode, [('state',4,9)])
    modules['mouse_video_inhibit'] = fixture(originals['mouse_video'], mode, [('state',4,1)])
    output.write_text(json.dumps({'modules':modules}))
    include.write_text(f'localparam CASE_COUNT = {len(CASES)};\nwire [CASE_COUNT-1:0] case_done;\n' + '\n'.join(instances) + '\n')


if __name__ == '__main__':
    main(sys.argv[1], *map(Path, sys.argv[2:]))
