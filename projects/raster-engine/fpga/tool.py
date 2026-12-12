"""Stage historical raster simulation fixtures and export assets."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fpga.workspace import fpgatool_command, resolve_tool_root

HARDWARE_SOURCES = {'__init__.py', 'board.py', 'format.py', 'image.py', 'loader.py', 'scanout.py',
    'diagnostics.py', 'top.py', 'capture.py', 'boot_capture.py', 'pingpong.py',
    'dynamic.py', 'dynamic_config.py', 'procedural_y.py', 'dynamic_top.py', 'dynamic_capture.py',
    'demand_text.py', 'demand_x.py', 'demand_y.py', 'demand_compile.py', 'demand_producer.py', 'compositor.py', 'font_v2.py', 'scene_font.py', 'scene_compile.py', 'scene_memory.py', 'scene_loader.py', 'scene_y.py',
    'scene_dynamic.py', 'scene_live.py', 'scene_assets.py', 'asset_probe.py', 'scene_top.py', 'scene_capture.py', 'scene_boot_capture.py', 'scene_diagnostics.py'}

HARDWARE_SOURCES |= {p.name for p in (ROOT/'fpga').glob('demand*.py')}
HARDWARE_SOURCES |= {'endpoint_frontier.py', 'endpoint_sort.py', 'geometry_memory.py', 'rounded_format.py', 'composition_cost.py', 'rounded_assets.py'}


def read_timing(path):
    clocks={name:{'achieved_mhz':float(rate),'required_mhz':float(required),'status':status}
        for name,rate,status,required in re.findall(
            r"Max frequency for clock\s+'([^']+)': ([0-9.]+) MHz \((PASS|FAIL) at ([0-9.]+) MHz\)",
            Path(path).read_text())}
    # The 100 MHz process only contains the MMCM. It may have no timed
    # register paths; the complete raster datapath must meet 148.5 MHz.
    if 148.5 not in {clock['required_mhz'] for clock in clocks.values()}:
        raise ValueError('Final routing report does not contain the required pixel clock')
    if any(clock['status']!='PASS' for clock in clocks.values()):
        raise ValueError('Final FPGA route failed its clock constraint; see '+str(path))
    return clocks


def verify_data_lanes(path, *, all_memories=False, packet_mode=False):
    from fpga.workspace import resolve_tool_root
    sys.path.insert(0, str(resolve_tool_root()/'toolchain/openxc7'))
    from raster_lane_contract import verify_data_lanes as check
    return check(json.loads(Path(path).read_text()), all_memories=all_memories, packet_mode=packet_mode)


def verify_dynamic_build(directory, producer):
    """A development selection must match the bitstream that was verified."""
    manifest = directory/'producer.json'
    if not manifest.is_file():
        raise ValueError('Build and verify the dynamic producer before loading it')
    info = json.loads(manifest.read_text())
    bitstream = directory/('raster_demand.bit' if producer == 'demand' else 'raster_scene.bit' if producer == 'scene' else 'raster_dynamic.bit')
    if info['producer'] != producer or info['bitstream_sha256'] != hashlib.sha256(bitstream.read_bytes()).hexdigest():
        raise ValueError('Dynamic bitstream differs from the requested/verified producer; rebuild it')


def stage(action):
    tool_root = resolve_tool_root()
    if not (tool_root/'fpgatool.py').is_file() or not (tool_root/'examples').is_dir():
        raise ValueError('Cannot locate fpgatool checkout from its PATH executable')
    # Separate simulation and synthesis copies: one command must not replace
    # imported source files while the other compiler is reading them.
    directory = tool_root/'build/raster-engine-source'/action
    stage_sources(directory)
    return tool_root, directory


def stage_sources(directory):
    """Populate an explicit destination from this project's source assets."""
    package = directory/'fpga'
    package.mkdir(parents=True, exist_ok=True)
    fonts = directory/'fonts'
    fonts.mkdir(exist_ok=True)
    canonical_font = ROOT.parent/'font/exports/Anana-Regular-v2.bin'
    shutil.copy2(canonical_font if canonical_font.is_file() else ROOT/'fonts/Anana-Regular-v2.bin',
                 fonts/'Anana-Regular-v2.bin')
    shutil.copy2(ROOT/'scene-font-metrics.json', directory/'scene-font-metrics.json')
    # Host-side scene validation and staged tests use the same text/layout
    # helpers as the simulator, rather than depending on a sibling mount.
    for source in ROOT.glob('*.py'):
        shutil.copy2(source, directory/source.name)
    digest=hashlib.sha256()
    for source in sorted((ROOT/'fpga').glob('*.py')):
        destination = package/source.name
        shutil.copy2(source, destination)
        # Nix source files are read-only; staged firmware is a writable copy
        # that the canonical overlay may replace. Never change the input.
        destination.chmod(destination.stat().st_mode | 0o200)
        if source.name in HARDWARE_SOURCES:
            digest.update(source.name.encode()+source.read_bytes())
    setup = ('import sys\nfrom pathlib import Path\n'
             'sys.path.insert(0, str(Path(__file__).resolve().parents[3]/"examples"))\n')
    for filename, module in [('raster_rom.py', 'top'), ('raster_capture.py', 'capture'),
                             ('raster_boot_capture.py', 'boot_capture'),
                             ('raster_dynamic.py', 'dynamic_top'),
                             ('raster_dynamic_capture.py', 'dynamic_capture'),
                             ('raster_scene.py', 'scene_top'),
                             ('raster_asset_probe.py', 'asset_probe'),
                             ('raster_scene_capture.py', 'scene_capture'),
                             ('raster_scene_boot_capture.py', 'scene_boot_capture'),
                             ('raster_demand_capture.py', 'demand_capture'),
                             ('raster_demand.py', 'demand_top'),
                             ('raster_demand_boot_capture.py', 'demand_boot_capture')]:
        (directory/filename).write_text(setup+f'from fpga.{module} import *\n# source: {digest.hexdigest()}\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('sim', 'export', 'program-font'))
    parser.add_argument('--font', type=Path, help='RFV2 font for scene layout, simulation, or program-font')
    parser.add_argument('--scene', type=Path, default=ROOT/'scenes/amber-components.json')
    parser.add_argument('--boot', action='store_true', help='simulate loading into empty RAM (sim only)')
    parser.add_argument('--binary', type=Path, help='capture an existing exported binary (sim only)')
    parser.add_argument('--dynamic', choices=('rectangle', 'stripes', 'scene', 'demand'),
                        help='development two-buffer Y producer; independent of the baked scene engine')
    args = parser.parse_args()
    if (args.boot or args.binary) and args.action != 'sim':
        parser.error('--boot and --binary require sim')
    if args.dynamic and args.dynamic not in ('scene', 'demand') and (args.boot or args.binary or args.action == 'export'):
        parser.error('--dynamic does not use a binary, boot loader, or export')
    try:
        if args.dynamic == 'demand':
            from fpga.demand_tool import run
            return run(args)
        from fpga.font_v2 import load_font, FONT_FILENAME
        font = load_font(args.font) if args.dynamic == 'scene' or args.action == 'program-font' else None
        if args.action == 'program-font':
            from fpga.font_v2 import DEFAULT_FONT
            subprocess.run([fpgatool_command(), 'program-file', str((args.font or DEFAULT_FONT).resolve()),
                '--board', 'basys3', '--name', FONT_FILENAME, '--type', 'font',
                '--reload-timeout', '15'], check=True)
            return 0
        scene=None
        if args.action in ('sim','export') and not args.binary and args.dynamic in (None, 'scene'):
            script = ('import {compileScene} from "./scene-model.js"; '
                      'console.log(JSON.stringify(compileScene(await Bun.file(process.argv[1]).json())));')
            scene = json.loads(subprocess.check_output(['bun', '-e', script, str(args.scene.resolve())],
                                                       cwd=ROOT, text=True))
        if args.action == 'export':
            # Historical engineering targets only. The GUI backend is RDC1-only.
            import tempfile
            if args.dynamic == 'scene':
                from fpga.scene_compile import compile_scene
                from fpga.font_v2 import SCENE_FILENAME
                image = compile_scene(scene, font)
                prefix = 'y-programs-'
                metrics = dict(engine='scene', fileName=SCENE_FILENAME,
                               fontFileName=FONT_FILENAME, **image.metrics)
            else:
                from fpga.image import bake
                from fpga.format import FLASH_BASE
                image = bake(scene)
                prefix = 'x-programs-'
                metrics = dict(flashAddress=FLASH_BASE, runs=len(image.runs))
            output = ROOT/'fpga/build'
            output.mkdir(parents=True, exist_ok=True)
            data = image.to_bytes()
            with tempfile.NamedTemporaryFile(prefix=prefix, suffix='.bin', dir=output, delete=False) as stream:
                stream.write(data)
                filename = stream.name
            print(json.dumps(dict(path=filename, filename=Path(filename).name, bytes=len(data), **metrics), indent=2))
            return 0
        staging = 'sim-boot' if args.boot else args.action
        tool_root, directory = stage(staging+'-dynamic' if args.dynamic else staging)
        if args.dynamic:
            (directory/'fpga/dynamic_config.py').write_text('STRIPES = '+str(args.dynamic == 'stripes')+'\n')
            for name in ('raster_dynamic.py', 'raster_dynamic_capture.py'):
                entry = directory/name
                entry.write_text(entry.read_text()+'# producer: '+args.dynamic+'\n')
        if args.action == 'sim' and args.dynamic == 'scene':
            from fpga.scene_compile import compile_scene, decode_scene
            image = args.binary.read_bytes() if args.binary else compile_scene(scene, font).to_bytes()
            decode_scene(image, font)
            (directory/'fpga/font.bin').write_bytes(font.binary)
            (directory/'fpga/scene.bin').write_bytes(image)
            entry = directory/('raster_scene_boot_capture.py' if args.boot else 'raster_scene_capture.py')
            entry.write_text(entry.read_text()+f'# image: {hashlib.sha256(image).hexdigest()}\n')
            entry.write_text(entry.read_text()+f'# font: {hashlib.sha256(font.binary).hexdigest()}\n')
            screenshot = ROOT/'fpga/build'/('scene-boot-simulation.png' if args.boot else 'scene-simulation.png')
            command = [fpgatool_command(), 'sim', str(entry), '--no-open', '--frames', '1', '--screenshot', str(screenshot)]
        elif args.action == 'sim' and args.dynamic:
            entry = directory/'raster_dynamic_capture.py'
            screenshot = ROOT/'fpga/build'/('dynamic-'+args.dynamic+'.png')
            command = [fpgatool_command(), 'sim', str(entry), '--no-open', '--frames', '1',
                       '--screenshot', str(screenshot)]
        elif args.action == 'sim':
            from fpga.image import bake, decode
            image=args.binary.read_bytes() if args.binary else bake(scene).to_bytes()
            decode(image)
            (directory/'fpga/simulation.bin').write_bytes(image)
            entry=directory/('raster_boot_capture.py' if args.boot else 'raster_capture.py')
            entry.write_text(entry.read_text()+f'# image: {hashlib.sha256(image).hexdigest()}\n')
            screenshot=ROOT/'fpga/build'/('boot-simulation.png' if args.boot else 'simulation.png')
            command = [fpgatool_command(), 'sim', str(entry),
                       '--no-open', '--frames', '1',
                       '--screenshot', str(screenshot)]
        if args.action == 'sim' and args.dynamic == 'scene':
            from fpga.hdl_capture import capture
            capture(tool_root, entry, screenshot)
        else:
            subprocess.run(command, check=True)
        if args.action == 'sim':
            from fpga.verify_capture import compare, compare_dynamic, compare_scene
            if args.dynamic == 'scene':
                print(compare_scene(directory/'fpga/scene.bin', screenshot, font=font))
            else:
                print(compare_dynamic(screenshot, stripes=args.dynamic == 'stripes') if args.dynamic
                      else compare(directory/'fpga/simulation.bin', screenshot))
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
