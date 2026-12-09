"""Make the mouse component's enabled-edge contract explicit in lowered RTL.

The pinned AUTO_PIPELINE compiler does not stall all pure-function pipeline
registers under a conditional call. After dffunmap, every sequential element
must be a positive-edge pixel DFF. Gate its D input with the component enable,
including the existing synchronous reset and enable logic now in its D cone.
This is a logical clock enable, never a gated clock. Initial state is retained.
"""
import json
from pathlib import Path
import sys


def gate(path, output):
    design = json.loads(path.read_text())
    if set(design['modules']) != {'mouse_video'}:
        raise ValueError('unexpected mouse elaboration hierarchy')
    module = design['modules']['mouse_video']
    clk = module['ports']['clk']['bits']
    enable = module['ports']['enable']['bits']
    if len(enable) != 1 or type(enable[0]) is not int:
        raise ValueError('invalid pixel enable')
    bit = max(b for n in module['netnames'].values() for b in n['bits'] if type(b) is int) + 1
    cells = module['cells']
    initial = {}
    pipeline_bits = set()
    for name, net in module['netnames'].items():
        if '.overlay_cursor_' in name and 'reg_stage' in name:
            pipeline_bits.update(net['bits'])
        for b, value in zip(net['bits'], reversed(net['attributes'].get('init', ''))):
            if value in '01':
                if initial.setdefault(b, value) != value:
                    raise ValueError('conflicting initial state')
    count = 0
    initialized = 0
    for name, cell in sorted(list(cells.items())):
        t = cell['type']
        if 'Q' not in cell['connections']:
            if any(k in cell['connections'] for k in ('CLK', 'C', 'G')) or any(s in t.lower() for s in ('latch', 'mem', 'ff')):
                raise ValueError(f'unreviewed sequential element: {name} {t}')
            continue
        connections = cell['connections']
        if t != '$dff' or connections['CLK'] != clk or int(cell['parameters']['CLK_POLARITY'], 2) != 1:
            raise ValueError(f'unsupported sequential element: {name} {t}')
        d, q = connections['D'], connections['Q']
        width = len(q)
        if width != len(d) or width != int(cell['parameters']['WIDTH'], 2):
            raise ValueError(f'invalid register width: {name}')
        for b in q:
            if b not in initial:
                if b not in pipeline_bits:
                    raise ValueError(f'uninitialized non-pipeline register: {name}')
                init_name = f'pixel_pipeline_init_{b}'
                if init_name in cells or init_name in module['netnames']:
                    raise ValueError('initialization alias collision')
                module['netnames'][init_name] = {'hide_name': 0, 'bits': [b], 'attributes': {'init': '0'}}
                initial[b] = '0'
                initialized += 1
        gated = list(range(bit, bit + width)); bit += width
        mux_name = f'pixel_enable_mux_{count}'
        net_name = f'pixel_enable_net_{count}'
        if any(n in cells or n in module['netnames'] for n in (mux_name, net_name)):
            raise ValueError('enable transform name collision')
        module['netnames'][net_name] = {'hide_name': 0, 'bits': gated, 'attributes': {}}
        cells[mux_name] = {'hide_name': 0, 'type': '$mux', 'parameters': {'WIDTH': format(width, '032b')}, 'attributes': {},
                           'port_directions': {'A':'input','B':'input','S':'input','Y':'output'},
                           'connections': {'A': q, 'B': d, 'S': enable, 'Y': gated}}
        connections['D'] = gated
        count += 1
    if not count:
        raise ValueError('missing pixel registers')
    print(f'Pixel enable applied to {count} positive-edge registers; initialized {initialized} previously unspecified pipeline bits')
    output.write_text(json.dumps(design))


if __name__ == '__main__':
    gate(*map(Path, sys.argv[1:]))
