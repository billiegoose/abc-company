"""Stage this folder for current fpgatool's checkout-local build requirement."""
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
    """Audit run banks, or every BRAM for the new scene target.

    The already verified RX01 target retains its original run-bank audit.
    Scene banks must avoid parity, including the Y row-pointer table.
    Audit the font block separately from scene banks because it uses parity as data.
    """
    design = json.loads(Path(path).read_text())
    bank_names = ('packet_low', 'packet_mid', 'packet_high') if packet_mode else ('run_low', 'run_mid', 'run_high')
    found = set()
    blocks = 0
    bram18 = 0
    bram36 = 0
    font_blocks = 0
    font_parity_bits = 0
    for module in design['modules'].values():
        parity_outputs = set()
        for name, cell in module.get('cells', {}).items():
            bank = next((bank for bank in bank_names if bank+'_' in name), None)
            if cell['type'] not in ('RAMB36E1', 'RAMB18E1'):
                continue
            if bank is not None:
                found.add(bank)
                blocks += 1
            if cell['type'] == 'RAMB18E1':
                bram18 += 1
            else:
                bram36 += 1
            if bank is None and not all_memories:
                continue
            font = all_memories and ('ram_scene_font_py_' in name or 'font_demand_top_py_' in name or 'font_demand_memory_py_' in name)
            if font:
                font_blocks += 1
                connections = cell['connections']
                widths = cell['parameters']
                data_bits, parity_bits = (32, 4) if packet_mode else (29, 3)
                if (cell['type'] != 'RAMB36E1' or
                        any(int(widths[key], 2) != 36 for key in ('READ_WIDTH_A', 'READ_WIDTH_B', 'WRITE_WIDTH_A')) or
                        int(widths['WRITE_WIDTH_B'], 2) != 0 or
                        sum(isinstance(bit, int) for bit in connections['DIADI']) != data_bits or
                        sum(isinstance(bit, int) for bit in connections['DIPADIP']) != parity_bits or
                        any(bit != '0' for bit in connections['DIBDI'] + connections['DIPBDIP'])):
                    raise ValueError('Unexpected font BRAM mapping: '+name)
                font_parity_bits += parity_bits
            else:
                for port in ('DIPADIP', 'DIPBDIP'):
                    if any(isinstance(bit, int) for bit in cell['connections'].get(port, ())):
                        raise ValueError('Memory uses a BRAM parity input: '+name)
            for port in ('CASCADEINA', 'CASCADEINB'):
                if any(isinstance(bit, int) for bit in cell['connections'].get(port, ())):
                    raise ValueError('Memory uses an unsupported native BRAM cascade: '+name)
            if not font:
                for port in ('DOPADOP', 'DOPBDOP'):
                    parity_outputs.update(bit for bit in cell['connections'].get(port, ()) if isinstance(bit, int))
        for name, cell in module.get('cells', {}).items():
            for port, direction in cell.get('port_directions', {}).items():
                if direction == 'input' and parity_outputs.intersection(cell['connections'][port]):
                    raise ValueError('Memory uses a BRAM parity output: '+name)
    if found != set(bank_names):
        raise ValueError('Mapped design does not contain all three data-only run banks')
    if all_memories and font_blocks != 1:
        raise ValueError('Expected exactly one font BRAM')
    return {'audit_scope': 'all_memories' if all_memories else 'run_banks',
            'run_bram_blocks': 0 if packet_mode else blocks, 'packet_bram_blocks': blocks if packet_mode else 0, 'bram18_blocks': bram18, 'bram36_blocks': bram36,
            'parity_payload_bits': font_parity_bits, 'font_bram36_blocks': font_blocks,
            'font_parity_payload_bits': font_parity_bits, 'scene_parity_payload_bits': 0,
            'native_cascades': 0}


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


def build_scene(tool_root, directory, target='raster_scene'):
    """Use the font-v2 guide's corrected timing model for this font consumer."""
    import shlex
    sys.path.insert(0, str(tool_root))
    import fpgatool as tool
    tool.ensure_podman()
    tool.ensure_nix_volume()
    pipelinec = tool.ensure_pipelinec()
    source = tool.container_design_path(directory/(target+'.py'))
    output = '/workspace/build/basys3/'+target
    # This manually scheduled design adds no automatic pipeline stages. Emit
    # the --comb final HDL once, then implement it with the normal board flow;
    # the informational throughput sweep otherwise synthesizes/routes it twice.
    # Patch only disposable build copies, retaining upstream final hooks and
    # the full final implementation/timing checks.
    wrapper = (tool_root/'toolchain/build-pipelinec.sh').read_text()
    invocation = '"$FPGA_TOOL_PIPELINEC_PYTHON" "$pipelinec_driver" "${pipelinec_args[@]}"'
    reporter = directory/'nextpnr-report.sh'
    reporter.write_text('#!/usr/bin/env bash\nset -euo pipefail\n'
        'exec "$FPGA_TOOL_REAL_NEXTPNR" --report top-timing.json '
        '--detailed-timing-report --write top-routed.json "$@"\n')
    reporter.chmod(0o755)
    final_hook = '''
if args.comb and args.no_synth and SYN.PIN_CONSTRAINTS_FILE:
    import os, OPEN_TOOLS
    os.environ['FPGA_TOOL_REAL_NEXTPNR'] = OPEN_TOOLS.GET_XC7_TOOL_PATH(OPEN_TOOLS.XC7_NEXTPNR_EXE)
    OPEN_TOOLS.XC7_NEXTPNR_EXE = ''' + repr(tool.container_design_path(reporter)) + '''
    if comb_timing_params is None:
        comb_timing_params = AUTO_PIPELINE.MultiMainTimingParams()
        comb_timing_params.TimingParamsLookupTable = AUTO_PIPELINE.GET_ZERO_ADDED_CLKS_TIMING_PARAMS_LOOKUP(parser_state)
    SYN.GENERATE_FINAL_BITSTREAM(parser_state, comb_timing_params)
'''
    direct = '''"$FPGA_TOOL_PIPELINEC_PYTHON" - "$pipelinec_driver" <<'PYSCENE'
import sys
from pathlib import Path
path = Path(sys.argv[1])
path.write_text(path.read_text() + ''' + repr(final_hook) + ''')
PYSCENE
"$FPGA_TOOL_PIPELINEC_PYTHON" "$pipelinec_driver" "${pipelinec_args[@]}" --no_synth'''
    if wrapper.count(invocation) != 1:
        raise ValueError('Upstream build wrapper changed; cannot locate PipelineC invocation')
    direct_wrapper = directory/'build-pipelinec-scene.sh'
    direct_wrapper.write_text(wrapper.replace(invocation, direct))
    script = directory/'build-scene.sh'
    script.write_text('set -euo pipefail\n'
        'export FPGA_TOOL_CHIPDB_DIR=/workspace/build/font-v2-timingdb\n'
        'python3 scripts/build_font_v2_timing_db.py --output "$FPGA_TOOL_CHIPDB_DIR"\n'
        'bash '+shlex.quote(tool.container_design_path(direct_wrapper))+' /opt/PipelineC '+shlex.quote(source)+' '+output+
        ' boards/basys3/pins.xdc xc7a35tcpg236-1 xc7a35tcpg236.bin --comb\n')
    command = tool.podman_base(pipelinec_dir=pipelinec)+[
        'nix', '--extra-experimental-features', 'nix-command flakes', 'develop',
        'path:/workspace/toolchain', '--command', 'bash', tool.container_design_path(script)]
    build = tool_root/'build/basys3'/target
    build.mkdir(parents=True, exist_ok=True)
    tool.run(command, log_path=build/'build.log')
    report = build/'pipelinec/top/open_tools_final.log'
    read_timing(report)
    shutil.copy2(report.with_name('top.bit'), build/(target+'.bit'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('build', 'load', 'program', 'sim', 'export', 'program-font'))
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
        target = 'raster_scene' if args.dynamic == 'scene' else 'raster_dynamic' if args.dynamic else 'raster_rom'
        build_directory = tool_root/'build/basys3'/target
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
        elif args.action == 'build':
            if args.dynamic:
                (build_directory/'producer.json').unlink(missing_ok=True)
            command = [fpgatool_command(), 'build', str(directory/(target+'.py')), '--comb']
        else:
            if args.dynamic:
                verify_dynamic_build(build_directory, args.dynamic)
            read_timing(tool_root/'build/basys3'/target/'pipelinec/top/open_tools_final.log')
            verify_data_lanes(tool_root/'build/basys3'/target/'pipelinec/top/top.json',
                              all_memories=args.dynamic == 'scene')
            command = [fpgatool_command(), args.action,
                       str(tool_root/'build/basys3'/target/(target+'.bit'))]
        if args.action == 'sim' and args.dynamic == 'scene':
            from fpga.hdl_capture import capture
            capture(tool_root, entry, screenshot)
        elif args.action == 'build' and args.dynamic == 'scene':
            build_scene(tool_root, directory)
        else:
            subprocess.run(command, check=True)
        if args.action == 'sim':
            from fpga.verify_capture import compare, compare_dynamic, compare_scene
            if args.dynamic == 'scene':
                print(compare_scene(directory/'fpga/scene.bin', screenshot, font=font))
            else:
                print(compare_dynamic(screenshot, stripes=args.dynamic == 'stripes') if args.dynamic
                      else compare(directory/'fpga/simulation.bin', screenshot))
        if args.action == 'build':
            report=tool_root/'build/basys3'/target/'pipelinec/top/open_tools_final.log'
            read_timing(report)
            memory = verify_data_lanes(report.parent/'top.json', all_memories=args.dynamic == 'scene')
            print(memory)
            destination = ROOT/'fpga/build'
            destination.mkdir(exist_ok=True)
            shutil.copy2(tool_root/'build/basys3'/target/(target+'.bit'), destination/(target+'.bit'))
            shutil.copy2(report,destination/('scene-timing.log' if args.dynamic == 'scene' else 'dynamic-timing.log' if args.dynamic else 'timing.log'))
            if args.dynamic:
                info = {'producer': args.dynamic,
                        'bitstream_sha256': hashlib.sha256((destination/(target+'.bit')).read_bytes()).hexdigest(),
                        'clocks': read_timing(report), 'memory': memory}
                (build_directory/'producer.json').write_text(json.dumps(info, indent=2)+'\n')
                (destination/('scene-build.json' if args.dynamic == 'scene' else 'dynamic-build.json')).write_text(json.dumps(info, indent=2)+'\n')
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
