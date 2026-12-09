"""Shared pixel-generator and mouse component synthesis; preserve both mapping profiles."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(request_file, source, output, enable_transform=None):
    request = json.loads(request_file.read_text())
    is_mouse = request['top'] == 'mouse_video'
    if is_mouse:
        if enable_transform is None or digest(enable_transform) != request.get('pixelEnableTransformSha256'):
            raise ValueError('missing or incorrect pixel enable transform')
    elif enable_transform is not None or 'pixelEnableTransformSha256' in request:
        raise ValueError('unexpected pixel enable transform')
    for item in request['sourceHashes']:
        if digest(source / item['path']) != item['sha256']:
            raise ValueError('video source digest mismatch')
    import PY_TO_LOGIC
    import C_TO_LOGIC
    import SYN
    import AUTO_PIPELINE
    rtl = Path('rtl').resolve()
    SYN.SYN_OUTPUT_DIRECTORY = str(rtl)
    SYN.TOP_LEVEL_MODULE = 'top'
    SYN.SYN_TOOL = SYN.GET_TOOL_MODULE('pyrtl')
    state = PY_TO_LOGIC.PARSE_FILE(str(source / request['sources'][-1]))
    C_TO_LOGIC.WRITE_0_ADDED_CLKS_INIT_FILES(state)
    timing = AUTO_PIPELINE.BUILD_FIXED_AUTO_PIPELINE_TIMING_PARAMS(state)
    SYN.WRITE_FINAL_FILES(timing, state)
    files = [(rtl / f).resolve() for f in (rtl / 'vhdl_files.txt').read_text().split()]
    if not files or len(set(files)) != len(files) or not all(f.is_relative_to(rtl) and f.is_file() and f.suffix == '.vhd' for f in files):
        raise ValueError('invalid video generated HDL list')
    top = request['top']
    script = Path('video.ys')
    commands = [
        'ghdl --std=08 -frelaxed ' + ' '.join(map(str, files)) + ' -e top',
        'cd top', 'rename clk_148p5 clk', 'cd ..', f'rename top {top}',
        f'hierarchy -check -top {top}', 'proc', 'flatten', 'delete t:$scopeinfo',
        'setattr -unset keep', 'setattr -unset syn_keep', 'setattr -unset dont_touch',
        'opt',
    ]
    with open('synthesis.log', 'w') as log:
        def run_yosys(commands):
            script.write_text('\n'.join(commands) + '\n')
            subprocess.run(['yosys', '-Q', '-T', '-m', os.environ['PYPELINEC_YOSYS_GHDL_PLUGIN'], '-s', str(script)], stdout=log, stderr=subprocess.STDOUT, check=True)
        if is_mouse:
            run_yosys(commands + ['dffunmap', 'write_json ungated.json'])
            subprocess.run([sys.executable, str(enable_transform), 'ungated.json', 'gated.json'], stdout=log, stderr=subprocess.STDOUT, check=True)
            commands = ['read_json gated.json', 'opt']
        run_yosys(commands + [
            'check -assert', 'write_json coarse.json', 'write_verilog -noattr coarse.v',
            f'synth_xilinx -flatten -abc9 -family xc7 -top {top} -noiopad -noclkbuf' + (' -nosrl' if is_mouse else ''),
            'delete t:$scopeinfo', 'check -assert', 'write_json mapped.json', 'write_verilog -noattr mapped.v',
        ])
    expected = {'clk': ('input', 1)} | {name: (p['direction'], p['width']) for name, p in request['ports'].items()}
    resources = {}
    for filename in ('coarse.json', 'mapped.json'):
        module = json.loads(Path(filename).read_text())['modules'][top]
        actual = {name: (p['direction'], len(p['bits'])) for name, p in module['ports'].items()}
        if actual != expected:
            raise ValueError(f'{filename}: video port ABI mismatch: {actual} != {expected}')
        clk = module['ports']['clk']['bits']
        for cell in module['cells'].values():
            t = cell['type']
            if filename == 'mapped.json':
                resources[t] = resources.get(t, 0) + 1
                if t in ('FDRE', 'FDSE', 'FDCE', 'FDPE'):
                    if cell['connections']['C'] != clk:
                        raise ValueError('non-pixel sequential clock')
                elif t not in {'INV', 'CARRY4', 'MUXF7', 'MUXF8', 'LUT1', 'LUT2', 'LUT3', 'LUT4', 'LUT5', 'LUT6'}:
                    raise ValueError(f'unsupported pixel component primitive {t}')
    if not any(t.startswith('FD') for t in resources):
        raise ValueError('missing sequential pixel logic')
    output.mkdir()
    for name in ('coarse.json', 'mapped.json', 'coarse.v', 'mapped.v', 'synthesis.log'):
        (output / name).write_bytes(Path(name).read_bytes())
    (output / 'receipt.json').write_text(json.dumps({'request': request, 'sha256': {n: digest(output / n) for n in ('coarse.json', 'mapped.json', 'coarse.v', 'mapped.v')}, 'resources': resources}, indent=2, sort_keys=True) + '\n')


if __name__ == '__main__':
    main(*map(Path, sys.argv[1:]))
