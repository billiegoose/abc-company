#!/usr/bin/env python3
"""Stage, simulate, and route the on-chip Amber Components board demo."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
TOOL = PROJECT.parents[1] / 'tools/fpgatool'
sys.path[:0] = [str(PROJECT), str(TOOL)]

import fpgatool
from fpga.demand_fixed_compile import compile_fixed_scene
from fpga.font_v2 import load_font
from fpga.tool import stage
from scripts.analyze_x_programs import compile_scene as read_scene
from scripts.rounded_pixel_reference import RoundedPixelReference

ENTRY = 'amber_components_fixed_radius_1080p60_pipelined.py'
BITSTREAM = 'amber-components-fixed-radius-1080p60-basys3'


def stage_capture(name, image, entrants, font, *, simulation):
    _, source = stage(name + ('-sim' if simulation else ''))
    for path in sorted((HERE/'fpga').glob('*.py')):
        shutil.copy2(path, source/'fpga'/path.name)
    if simulation:
        capture = source/'fpga/demand_capture.py'
        body = capture.read_text()
        start = body.index('from fpga.fixed_components_clock')
        end = body.index('@MAIN(74.25)', start)
        body = body[:start] + 'video_memory_clock: AsyncWire[uint1_t]\n\n\n' + body[end:]
        body = body.replace('def scan_components():', 'def scan_components(test_pixel_clock: uint1_t):\n    video_memory_clock = test_pixel_clock')
        body = body.replace('locked: uint1_t = synchronize_clock_lock(pixel_locked)', 'locked: uint1_t = 1')
        capture.write_text(body)
    digest = hashlib.sha256()
    for filename, data in (('demand-scene.bin', image.to_bytes()), ('font.bin', font.binary),
                           ('fixed-radius-entrants.json', json.dumps(entrants).encode())):
        (source/'fpga'/filename).write_bytes(data)
    for path in sorted((source/'fpga').iterdir()):
        if path.is_file():
            digest.update(path.name.encode() + path.read_bytes())
    entry = source/ENTRY
    entry.write_text('import sys\nfrom pathlib import Path\n'
                     'sys.path.insert(0, str(Path(__file__).resolve().parents[3]/"examples"))\n'
                     f'from fpga.demand_capture import *\n# input hash: {digest.hexdigest()}\n')
    return entry


def run_board(build, entry, seed):
    fpgatool.ensure_podman()
    fpgatool.ensure_nix_volume()
    compiler = fpgatool.ensure_pipelinec()
    timing = TOOL/'build/font-v2-timingdb'
    for name in ('elaborate.sh', 'map.sh', 'route.sh', 'pack.sh', 'prepare_mapping.py'):
        shutil.copy2(HERE/name, build/name)
    prefix = fpgatool.podman_base(pipelinec_dir=compiler)
    prefix[-1:-1] = ['--env', 'FPGA_TOOL_CHIPDB_DIR=/workspace/build/font-v2-timingdb']
    prefix += ['nix', '--extra-experimental-features', 'nix-command flakes',
               'develop', 'path:/workspace/toolchain', '--command']
    container = fpgatool.container_design_path
    if not all((timing/name).is_file() for name in ('xc7a35tcpg236.bin','timing-audit.json')):
        if timing.exists():
            raise ValueError(f'Timing database is incomplete: {timing}')
        fpgatool.run(prefix+['python3', 'scripts/build_font_v2_timing_db.py', '--output',
                            container(timing)], log_path=build/'timing-database.log')
    commands = (
        ('elaborate.sh', '/opt/PipelineC', container(entry), container(build),
         'boards/basys3/pins.xdc', 'xc7a35tcpg236-1', 'xc7a35tcpg236.bin', '--comb'),
        ('map.sh', container(build), str(seed)),
        ('pack.sh', container(build), BITSTREAM),
    )
    for script, *args in commands:
        log = build/(Path(script).stem+'.log')
        print(f'{script} → {log}', flush=True)
        try:
            fpgatool.run(prefix + ['bash', container(build/script), *args], log_path=log)
        finally:
            print(log.read_text()[-3000:], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'simulate', 'build'))
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--output', default='amber_components_fixed_radius_checkpoint')
    args = parser.parse_args()
    if not args.output.isidentifier():
        parser.error('--output must be a directory name using letters, digits and underscores')
    simulation = args.action == 'simulate'
    output = args.output + ('_sim' if simulation else '')
    build = TOOL/'build/basys3'/output
    if build.exists():
        raise FileExistsError(build)
    scene = read_scene(PROJECT/'scenes/amber-components.json')
    for shape in scene['shapes']:
        if shape.get('radius'):
            shape['radius'] = 8 if min(shape['w'], shape['h']) >= 16 else 0
    font = load_font()
    image, entrants, peak = compile_fixed_scene(scene, font)
    if peak > 8:
        raise ValueError(f'Scene needs {peak} pending edges, the prototype fits eight')
    entry = stage_capture(args.output, image, entrants, font, simulation=simulation)
    print(f'{len(entrants)} entrant endpoints, peak frontier {peak} → {entry}', flush=True)
    if args.action == 'prepare':
        return
    build.mkdir(parents=True, exist_ok=False)
    if simulation:
        reference = RoundedPixelReference(scene, font)
        with (build/'expected-frame.rgb444').open('wb') as out:
            for row in range(1080):
                out.write(struct.pack('<1920H', *(image.palette[layer] for layer in reference.render(row))))
        verify = build/'verify_frame.py'
        shutil.copy2(HERE/'verify_frame.py', verify)
        subprocess.run(['/bin/bash', '-c', 'ulimit -s 65532 && exec "$@"',
                        'verify', sys.executable, str(verify), str(entry)], check=True)
    else:
        run_board(build, entry, args.seed)


if __name__ == '__main__':
    main()
