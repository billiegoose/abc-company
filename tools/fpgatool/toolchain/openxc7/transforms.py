"""Explicit, reusable XC7 netlist transformations (no target-name dispatch)."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'scripts'))
from pad_bram_data_lanes import pad_memories
from buffer_bram_inputs import buffer_inputs, encode


def coarse(out):
    lines=(out/'top_yosys.ys').read_text().splitlines()
    imports=[line for line in lines if line.startswith('ghdl ')]
    assert len(imports)==1
    (out/'fixed-coarse.ys').write_text(imports[0]+'\n'
        'synth_xilinx -flatten -abc9 -nosrl -arch xc7 -top top -run begin:map_memory\n'
        'write_rtlil fixed-coarse.il\n')
    (out/'fixed-map.ys').write_text('read_verilog -lib -specify +/xilinx/cells_sim.v\n'
        'read_verilog -lib +/xilinx/cells_xtra.v\n'
        'read_json fixed-padded.json\nhierarchy -check -top top\n'
        'setattr -set keep 1 w:* a:ASYNC_REG=TRUE %i\n'
        'synth_xilinx -flatten -abc9 -nosrl -arch xc7 -top top -run map_memory:\n'
        'check -assert\nwrite_json fixed-mapped.json\n')


def pad_document(doc, config):
    selected, styles = set(), {}
    for name, cell in doc['modules']['top']['cells'].items():
        if cell['type'] != '$mem_v2':
            continue
        attrs = cell.setdefault('attributes', {})
        if (any(fragment in name for fragment in config['padding_names']) or
                attrs.get('ram_style') == 'block' and any(fragment in name for fragment in config['padding_marked_names'])):
            selected.add(name)
            attrs['ram_style'] = 'block'
        else:
            styles[name] = attrs.pop('ram_style', None)
    if len(selected) != config['padding_count']:
        raise ValueError(f'Expected {config["padding_count"]} padding candidates; found {sorted(selected)}')
    result, report = pad_memories(doc)
    if {row['name'] for row in report} != selected:
        raise ValueError('Unexpected padding selection')
    for name, style in styles.items():
        if style is not None:
            result['modules']['top']['cells'][name]['attributes']['ram_style'] = style
    return result, report


def pad(out, config):
    result, report = pad_document(json.loads((out/'fixed-coarse.json').read_text()), config)
    (out/'fixed-padded.json').write_bytes(encode(result))
    (out/'fixed-padding-audit.json').write_text(json.dumps(report, indent=2)+'\n')


def normalize(doc):
    repaired = []
    cells = doc['modules']['top']['cells']
    for name, cell in list(cells.items()):
        typ, pins = cell['type'], cell['connections']
        if typ == '$scopeinfo':
            del cells[name]
        elif typ.startswith('FD') and pins.get('D') == ['x']:
            if typ != 'FDSE' or pins['CE'] != pins['S'] or int(cell['parameters'].get('IS_S_INVERTED', '0'), 2):
                raise ValueError('Undefined register input is not proved irrelevant: '+name)
            pins['D'] = ['0']
            repaired.append(name)
    return repaired


def post_map(out, config):
    doc = json.loads((out/('fixed-mapped.json' if 'pad-bram-data-lanes' in config['transforms'] else 'top.json')).read_text())
    if 'normalize-xc7' in config['transforms']:
        if 'pad-bram-data-lanes' not in config['transforms']:
            (out/'mapped-before-normalization.json').write_bytes(encode(doc))
        repaired = normalize(doc)
        (out/'normalization-audit.json').write_text(json.dumps(repaired)+'\n')
    if 'buffer-bram-inputs' in config['transforms']:
        (out/'unbuffered.json').write_bytes(encode(doc))
        doc, report = buffer_inputs(doc, include_parity=config['buffer_parity'])
        (out/'hold-repair-audit.json').write_text(json.dumps(report, indent=2)+'\n')
    (out/'top.json').write_bytes(encode(doc))


def read(path):
    return json.loads(path.read_text())


def config_for(impl):
    return {key: getattr(impl, key) for key in ('transforms', 'padding_names', 'padding_marked_names', 'padding_count', 'buffer_parity')}


def check_padding(out, impl):
    result, report = pad_document(read(out/'fixed-coarse.json'), config_for(impl))
    if encode(result) != (out/'fixed-padded.json').read_bytes() or report != read(out/'fixed-padding-audit.json'):
        raise ValueError('BRAM padding projection evidence differs')
    # When normalization is selected, its replay checks this handoff (and
    # buffering, if selected, checks the remaining link to top.json). Otherwise
    # post_map must publish the unchanged mapped document in canonical encoding.
    if 'normalize-xc7' not in impl.transforms:
        if encode(read(out/'fixed-mapped.json')) != (out/'top.json').read_bytes():
            raise ValueError('BRAM padding mapped handoff evidence differs')
    return report


def check_normalization(out, impl):
    source = 'fixed-mapped.json' if 'pad-bram-data-lanes' in impl.transforms else 'mapped-before-normalization.json'
    doc = read(out/source)
    repairs = normalize(doc)
    final = 'unbuffered.json' if 'buffer-bram-inputs' in impl.transforms else 'top.json'
    if encode(doc) != (out/final).read_bytes() or repairs != read(out/'normalization-audit.json'):
        raise ValueError('Mapped normalization evidence differs')
    return repairs


def check_buffering(out, routed, impl):
    original = read(out/'unbuffered.json')
    result, report = buffer_inputs(original, include_parity=impl.buffer_parity)
    if (encode(original) != (out/'unbuffered.json').read_bytes() or
            encode(result) != (out/'top.json').read_bytes() or report != read(out/'hold-repair-audit.json')):
        raise ValueError('BRAM identity-LUT projection evidence differs')
    cells = routed['modules']['top']['cells']
    for change in report['changes']:
        cell = cells.get(change['lut'], {})
        if cell.get('parameters', {}).get('INIT') != '10' or cell.get('attributes', {}).get('X_ORIG_TYPE') != 'LUT1':
            raise ValueError('BRAM repair LUT missing from routed design: '+change['lut'])
    return report


def evidence_files(impl):
    files = []
    if 'pad-bram-data-lanes' in impl.transforms:
        files += ['fixed-coarse.json', 'fixed-padded.json', 'fixed-padding-audit.json', 'fixed-mapped.json']
    if 'normalize-xc7' in impl.transforms:
        files += ['normalization-audit.json']
        if 'pad-bram-data-lanes' not in impl.transforms:
            files += ['mapped-before-normalization.json']
    if 'buffer-bram-inputs' in impl.transforms:
        files += ['unbuffered.json', 'hold-repair-audit.json']
    return ['pipelinec/top/'+name for name in files]


if __name__ == '__main__':
    phase, directory, options = sys.argv[1:]
    out, config = Path(directory), json.loads(options)
    if phase == 'coarse':
        coarse(out)
    elif phase == 'pad':
        pad(out, config)
    elif phase == 'post-map':
        post_map(out, config)
    else:
        raise ValueError(phase)
