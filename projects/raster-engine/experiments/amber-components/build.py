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
from fpga.demand_curve_compile import compile_curve_scene
from fpga.demand_curve_layout import RDC1_CURVES, RDC2_CURVES
from fpga.rounded_format import verify_composition_budget
from fpga.demand_fixed_compile import compile_fixed_scene
from fpga.font_v2 import load_font
from fpga.tool import stage
from scripts.analyze_x_programs import compile_scene as read_scene
from scripts.rounded_pixel_reference import RoundedPixelReference

ENTRY = 'amber_components_fixed_radius_1080p60_pipelined.py'
BITSTREAM = 'amber-components-fixed-radius-1080p60-basys3'


def stage_capture(name, image, entrants, font, *, simulation, curves=None, boot_write=False, flash_write=False, scene=None, boot_descriptors=False, flash_descriptors=False, flash_codepoints=False, flash_palette=False, flash_entrants=False, flash_all=False, curve_version=1):
    if flash_all:
        flash_write = flash_descriptors = flash_codepoints = flash_palette = flash_entrants = True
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
    curve_asset = source/'fpga/corner-deltas.json'
    if curves is None:
        curve_asset.unlink(missing_ok=True)
    else:
        words = curves.deltas
        if curve_version == 2 and (boot_write or flash_write):
            # Diagnostic data occupies only unreferenced profile pairs.
            assert len(words) == curves.pair_count * RDC2_CURVES.pair_words
            words = words + tuple((i ^ (i >> 4)) % 9 for i in range(len(words), RDC2_CURVES.words))
            if curves.pair_count < 16:
                words = words[:-1] + (8,)
        curve_asset.write_text(json.dumps(dict(version=curve_version, words=words, max_left_step=curves.max_left_step, boot_write=boot_write, flash_write=flash_write, boot_descriptors=boot_descriptors, flash_descriptors=flash_descriptors, flash_codepoints=flash_codepoints, flash_palette=flash_palette, flash_entrants=flash_entrants)))
    if boot_write:
        capture = source/'fpga/demand_capture.py'
        text = capture.read_text()
        idle = '    idle_ready: Reg[uint1_t] = 1\n    saved_idle_ready: uint1_t = idle_ready\n    idle_ready = 1\n    assets = demand_load_t(ready=saved_idle_ready,error=0,palette_write=0,\n        edge_write=0,text_write=0,codepoint_write=0,index=0,data=0,\n        edge_count=0,text_count=0,codepoint_count=0,font_layout=0,curve_write=0)'
        assert text.count(idle) == 1
        capture.write_text(text.replace(idle, '    assets = _boot()'))
    if flash_write or flash_descriptors or flash_codepoints or flash_palette or flash_entrants:
        from flash_curve_capture import stage_flash_capture
        stage_flash_capture(source, scene, font, curves, simulation, curve_version=curve_version, descriptors=flash_descriptors, codepoints=flash_codepoints, palette=flash_palette, entrants=flash_entrants, combined=flash_all)
    # Pypeline requires exactly one instantiated writer for every global
    # wire. Remove diagnostics belonging to inactive checkpoint variants.
    capture = source/'fpga/demand_capture.py'
    body = capture.read_text()
    def remove(fragment):
        nonlocal body
        assert body.count(fragment) == 1, fragment
        body = body.replace(fragment, '')
    if not (flash_write or (curve_version == 2 and boot_write)):
        remove('curve_verified: Wire[uint1_t]\ncurve_verify_error: Wire[uint1_t]\n')
        remove('@hw_func\ndef report_curve_check(ready: uint1_t, error: uint1_t) -> uint1_t:\n    curve_verified = ready\n    curve_verify_error = error\n    return ready\n\n\n')
        remove('    if uint1_t(int(_flash_write or _verify_boot_curves)):\n        ready = assets.ready & curve_verified & (~curve_verify_error)\n')
    if not (boot_descriptors or flash_descriptors):
        remove('descriptor_ready: Wire[uint1_t]\ndescriptor_error: Wire[uint1_t]\n')
        remove('@hw_func\ndef report_descriptor_check(ready: uint1_t, error: uint1_t) -> uint1_t:\n    descriptor_ready = ready\n    descriptor_error = error\n    return ready\n\n\n')
        remove('    if uint1_t(int(_descriptor_boot or _descriptor_flash)):\n        ready = ready & descriptor_ready & (~descriptor_error)\n')
    if flash_codepoints:
        start = body.index('@MAIN(74.25)\ndef demand_text_memory():')
        end = body.index('request: AsyncWire[row_request_t]',start)
        body = body[:start] + '@MAIN(74.25)\ndef demand_text_memory():\n    result = _codepoint_boot(boot_assets,text_request,uint1_t(1))\n    text_response = result.data\n    codepoint_ready = result.ready\n    codepoint_error = result.error\n\n\n' + body[end:]
    else:
        remove('codepoint_ready: Wire[uint1_t]\ncodepoint_error: Wire[uint1_t]\n')
        remove('    if uint1_t(int(_codepoint_flash)):\n        ready = ready & codepoint_ready & (~codepoint_error)\n')
    if flash_palette:
        body = body.replace('from fpga.demand_codepoint_boot import make_codepoint_flash_boot',
            'from fpga.demand_codepoint_boot import make_codepoint_flash_boot\n'
            'from fpga.demand_palette_boot import make_palette_boot_check\n'
            'import fpga.demand_palette_bridge as palette_boot')
        body = body.replace('_scanout = make_moving_scanout(_image.palette,',
            '_palette_check = make_palette_boot_check(_image.palette)\n'
            '_scanout = make_moving_scanout(None, palette_reader=palette_boot.read_palette,')
        body = body.replace('    boot_ready = ready',
            '    write_error: uint1_t = palette_boot.service_palette(video_memory_clock,assets)\n'
            '    checked: uint1_t = synchronize_bit(palette_boot.verified)\n'
            '    check_error: uint1_t = synchronize_bit(palette_boot.verify_error)\n'
            '    palette_error: uint1_t = write_error | check_error\n'
            '    ready = ready & checked & (~palette_error)\n'
            '    boot_ready = ready')
        body = body.replace('    scan = _scanout(_timing(), locked & ready, completed, success)',
            '    start: uint1_t = synchronize_bit(palette_boot.written)\n'
            '    checked = _palette_check(start,palette_boot.response_valid,palette_boot.response_address,palette_boot.response_data)\n'
            '    scan = _scanout(_timing(), locked & ready & checked.ready, completed, success)\n'
            '    palette_boot.select_palette_read(checked,scan.rendering)')
        assert 'palette_boot.select_palette_read' in body and 'palette_boot.service_palette' in body
    if flash_entrants:
        body = body.replace('from fpga.demand_codepoint_boot import make_codepoint_flash_boot',
            'from fpga.demand_codepoint_boot import make_codepoint_flash_boot\n'
            'from fpga.demand_entrant_boot import make_entrant_flash_source')
        body = body.replace('boot_assets: Wire[demand_load_t]',
            'entrant_ready: Wire[uint1_t]\nentrant_error: Wire[uint1_t]\nentrant_fault_code: Wire[uint16_t]\nboot_assets: Wire[demand_load_t]')
        body = body.replace('if _descriptor_flash:',
            '@hw_func\ndef report_entrant_check(ready: uint1_t, error: uint1_t, code: uint16_t) -> uint1_t:\n'
            '    entrant_ready = ready\n    entrant_error = error\n    entrant_fault_code = code\n    return ready\n\n\n'
            'if uint1_t(1):\n    _boot = no_curve_boot\n'
            '    _entrant_source = make_entrant_flash_source(_fixed_entrants,read_curve_assets,report_entrant_check)\n'
            '    _producer = make_fixed_producer(_image,_fixed_entrants,tuple(_curves[\'words\']),_curves[\'max_left_step\'],entrant_source=_entrant_source)\n'
            'elif _descriptor_flash:')
        body = body.replace('if uint1_t(1):\n    _boot = no_curve_boot', 'if True:\n    _boot = no_curve_boot')
        body = body.replace('    boot_ready = ready',
            '    ready = ready & entrant_ready & (~entrant_error)\n    boot_ready = ready')
        assert 'entrant_source=_entrant_source' in body and 'ready & entrant_ready' in body
    if flash_all:
        # The curve path owns only curve writes. The descriptor and entrant
        # adapters consume the unmodified shared loader stream separately.
        old = '    _producer = make_fixed_producer(_image,_fixed_entrants,tuple(_curves[\'words\']),_curves[\'max_left_step\'],entrant_source=_entrant_source)'
        assert body.count(old) == 1
        body = body.replace(old,
            '    _descriptor_source = make_descriptor_flash_source(_image.texts,read_curve_assets,report_descriptor_check)\n'
            '    _producer = make_fixed_producer(_image,_fixed_entrants,None,_curves[\'max_left_step\'],\n'
            '        curve_assets_reader=read_curve_only_assets,curve_verify_words=tuple(_curves[\'words\']),\n'
            '        curve_check_reporter=report_curve_check,descriptor_source=_descriptor_source,entrant_source=_entrant_source)')
        marker = '@hw_func\ndef no_curve_boot()'
        assert body.count(marker) == 1
        body = body.replace(marker,
            '@hw_func\ndef read_curve_only_assets() -> demand_load_t:\n'
            '    result: demand_load_t = boot_assets\n'
            '    result.text_write = 0\n    result.edge_write = 0\n'
            '    result.codepoint_write = 0\n    result.palette_write = 0\n'
            '    return result\n\n\n'+marker)
    compile(body, str(capture), 'exec')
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


def run_board(build, entry, seed, bitstream, *, buffer_bram_inputs=False):
    if buffer_bram_inputs:
        (build/'buffer-bram-inputs.json').write_text('{}\n')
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
        ('pack.sh', container(build), bitstream),
    )
    for script, *args in commands:
        log = build/(Path(script).stem+'.log')
        print(f'{script} → {log}', flush=True)
        try:
            fpgatool.run(prefix + ['bash', container(build/script), *args], log_path=log)
        finally:
            print(log.read_text()[-3000:], flush=True)



def stage_firmware(args, build, scene, font):
    _, directory = stage(args.output + ('-file-sim' if args.action == 'simulate-file' else ''))
    for path in sorted((HERE/'fpga').glob('*.py')):
        shutil.copy2(path, directory/'fpga'/path.name)
    (directory/'fpga/font.bin').write_bytes(font.binary)
    build.mkdir(parents=True, exist_ok=False)
    (build/'live-rounded.json').write_text(json.dumps(dict(version=2 if args.rdc2 else 1))+'\n')
    source = directory/'fpga/rounded_top.py'
    text = source.read_text()
    assert text.count('ROUNDED_VERSION = 1') == 1
    if args.rdc2:
        text = text.replace('ROUNDED_VERSION = 1', 'ROUNDED_VERSION = 2')
    compile(text, str(source), 'exec')
    source.write_text(text)
    entry = directory/'raster_rounded.py'
    entry.write_text('import sys\nfrom pathlib import Path\n'
                     'sys.path.insert(0, str(Path(__file__).resolve().parents[3]/"examples"))\n'
                     'from fpga.rounded_top import *\n')
    if args.cold_only:
        source = directory/'fpga/rounded_top.py'
        text = source.read_text()
        old = 'load_rounded_scene(file_port, board_live_flash.reload_request,\n        board_live_flash.clear_error,'
        assert text.count(old) == 1
        text = text.replace(old, 'load_rounded_scene(file_port, uint1_t(0),\n        uint1_t(0),')
        compile(text, str(source), 'exec')
        source.write_text(text)
        (build/'cold-only.json').write_text('{}\n')
    if args.staged_vbi:
        from stage_vbi_commit import stage_vbi_commit
        stage_vbi_commit(directory/'fpga/rounded_top.py')
        (build/'staged-vbi.json').write_text('{}\n')
    if args.action == 'firmware':
        if args.switch_probe:
            from stage_switch_probe import stage_switch_probe
            stage_switch_probe(directory/'fpga/rounded_top.py', TOOL/'examples/hardware/file_bus.py')
            (build/'switch-probe.json').write_text('{}\n')
        if args.lease_cycle:
            from stage_lease_probe import stage_lease_probe
            stage_lease_probe(directory/'fpga/rounded_top.py')
            (build/'lease-cycle.json').write_text('{}\n')
        run_board(build, entry, args.seed, 'raster-rounded-1080p60-basys3',
                  buffer_bram_inputs=args.buffer_bram_inputs)
        return
    from simulate_file import simulate_file
    simulate_file(directory, entry, build, scene, font, version=2 if args.rdc2 else 1, lease_cycle=args.lease_cycle, reload_cycle=args.reload_cycle, distinct_cycle=args.distinct_cycle, staged_vbi=args.staged_vbi, max_staged_scene=args.max_staged_scene)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'simulate', 'build', 'firmware', 'simulate-file'))
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--scene-radii', action='store_true', help='render the original Amber Components corner radii')
    parser.add_argument('--output')
    parser.add_argument('--max-staged-scene', action='store_true', help='stress a maximum-length RDC2 submission in distinct-scene HDL simulation')
    parser.add_argument('--staged-vbi', action='store_true', help='stage RDC2 in ordinary RAM and commit during vertical blank')
    parser.add_argument('--rdc2', action='store_true', help='experimental scene-independent RDC2 firmware')
    parser.add_argument('--scene', choices=('amber-components','paint','breakout'),
                        help='select the input fixture for simulate-file')
    parser.add_argument('--rdc2-static', choices=('amber-components','paint','breakout'),
                        help='qualify expanded curve geometry with configuration-initialized assets at 1080p60')
    parser.add_argument('--boot-curves', action='store_true', help='write baked-in curve data into empty BRAM before admitting frames')
    parser.add_argument('--flash-curves', action='store_true', help='load only the curve table from the named flash scene and verify BRAM')
    parser.add_argument('--boot-descriptors', action='store_true', help='populate and verify initially empty descriptor memory')
    parser.add_argument('--flash-descriptors', action='store_true', help='decode the full named RDC1 file and populate only descriptor RAM')
    parser.add_argument('--flash-codepoints', action='store_true', help='decode the full RDC1 file and populate only Unicode memory')
    parser.add_argument('--flash-palette', action='store_true', help='qualify only the dual-clock palette through RDC1')
    parser.add_argument('--flash-entrants', action='store_true', help='qualify only the production entrant RAM through RDC1')
    parser.add_argument('--flash-all', action='store_true', help='qualify all five RDC1 destination memories together without reload')
    parser.add_argument('--buffer-bram-inputs', action='store_true', help='insert audited identity LUTs on direct FF-to-BRAM data inputs before routing')
    parser.add_argument('--cold-only', action='store_true', help='disable loader reload requests for production cold-load qualification')
    parser.add_argument('--lease-cycle', action='store_true', help='exercise production lease release/reacquisition with immutable assets')
    parser.add_argument('--reload-cycle', action='store_true', help='qualify actual production replacement with equivalent RDC1 files')
    parser.add_argument('--distinct-cycle', action='store_true', help='qualify replacement of visibly distinct scenes with different asset counts')
    parser.add_argument('--switch-probe', action='store_true', help='automatic and BTNC-controlled switching between two named RDC1 files')
    args = parser.parse_args()
    if args.max_staged_scene and (not args.staged_vbi or not args.rdc2 or not args.distinct_cycle or args.action != 'simulate-file'):
        parser.error('--max-staged-scene requires RDC2 staged VBI distinct-cycle simulation')
    if args.staged_vbi and (not args.rdc2 or args.action not in ('firmware','simulate-file') or args.lease_cycle or args.switch_probe):
        parser.error('--staged-vbi requires ordinary RDC2 firmware or file simulation')
    if args.rdc2 and (args.action not in ('firmware','simulate-file') or args.rdc2_static or args.scene_radii or args.switch_probe or args.lease_cycle):
        parser.error('--rdc2 supports ordinary firmware and file simulation; board switch and lease probes remain RDC1-only')
    if args.scene and args.action != 'simulate-file':
        parser.error('--scene requires simulate-file')
    if args.rdc2_static:
        if args.action not in ('prepare','simulate','build') or any((
                args.boot_descriptors, args.flash_descriptors, args.flash_codepoints, args.flash_palette,
                args.flash_entrants, args.flash_all, args.cold_only, args.lease_cycle, args.reload_cycle,
                args.distinct_cycle, args.switch_probe)):
            parser.error('--rdc2-static allows only isolated static assets or verified curve loading')
        args.scene_radii = True
        if args.output is None:
            args.output = ('rdc2_flash_' if args.flash_curves else 'rdc2_boot_' if args.boot_curves else 'rdc2_static_')+args.rdc2_static.replace('-','_')
    if args.switch_probe and (args.action != 'firmware' or args.cold_only or args.lease_cycle or args.reload_cycle or args.distinct_cycle):
        parser.error('--switch-probe requires isolated diagnostic production firmware')
    if args.distinct_cycle:
        args.reload_cycle = True
    if args.reload_cycle and (args.action != 'simulate-file' or args.cold_only or args.lease_cycle):
        parser.error('--reload-cycle requires simulate-file without --cold-only or --lease-cycle')
    if args.lease_cycle and (args.action not in ('simulate-file','firmware') or not args.cold_only):
        parser.error('--lease-cycle requires production firmware with --cold-only')
    if args.buffer_bram_inputs and args.action not in ('build','firmware'):
        parser.error('--buffer-bram-inputs requires a board build')
    if args.cold_only and args.action not in ('firmware','simulate-file'):
        parser.error('--cold-only requires production firmware')
    if args.flash_all and (not args.scene_radii or args.boot_descriptors or args.flash_descriptors or args.flash_codepoints or args.flash_palette or args.flash_entrants or args.boot_curves or args.flash_curves or args.action in ('firmware','simulate-file')):
        parser.error('--flash-all requires a combined static scene-radii build without individual switches')
    if args.flash_entrants and (not args.scene_radii or args.boot_descriptors or args.flash_descriptors or args.flash_codepoints or args.flash_palette or args.boot_curves or args.flash_curves or args.action in ('firmware','simulate-file')):
        parser.error('--flash-entrants requires an isolated static scene-radii build')
    if args.flash_palette and (not args.scene_radii or args.boot_descriptors or args.flash_descriptors or args.flash_codepoints or args.boot_curves or args.flash_curves or args.action in ('firmware','simulate-file')):
        parser.error('--flash-palette requires an isolated static scene-radii build')
    if args.flash_codepoints and (not args.scene_radii or args.boot_descriptors or args.flash_descriptors or args.boot_curves or args.flash_curves or args.action in ('firmware','simulate-file')):
        parser.error('--flash-codepoints requires an isolated static scene-radii build')
    if args.flash_descriptors and (not args.scene_radii or args.boot_descriptors or args.boot_curves or args.flash_curves or args.action in ('firmware','simulate-file')):
        parser.error('--flash-descriptors requires an isolated static scene-radii build')
    if args.boot_descriptors and (not args.scene_radii or args.boot_curves or args.flash_curves or args.action in ('firmware','simulate-file')):
        parser.error('--boot-descriptors requires an isolated static scene-radii build')
    if args.flash_curves and (args.boot_curves or not args.scene_radii or args.action in ('firmware','simulate-file')):
        parser.error('--flash-curves requires --scene-radii and excludes --boot-curves and full-scene firmware')
    if args.boot_curves and (not args.scene_radii or args.action in ('firmware','simulate-file')):
        parser.error('--boot-curves requires --scene-radii with prepare, simulate or build')
    if args.output is None:
        args.output = (('rounded_raster_rdc2_firmware' if args.rdc2 else 'rounded_raster_firmware') if args.action in ('firmware','simulate-file')
                       else 'amber_components_original_corners_1080p60' if args.scene_radii
                       else 'amber_components_fixed_radius_checkpoint')
    if not args.output.isidentifier():
        parser.error('--output must be a directory name using letters, digits and underscores')
    simulation = args.action in ('simulate','simulate-file')
    output = args.output + ('_sim' if simulation else '')
    build = TOOL/'build/basys3'/output
    if build.exists():
        raise FileExistsError(build)
    scene = read_scene(PROJECT/'scenes'/((args.rdc2_static or args.scene or 'amber-components')+'.json'))
    if args.rdc2_static or args.scene:
        scene = dict(scene, width=1920, height=1080)
    font = load_font()
    if args.action in ('firmware','simulate-file'):
        stage_firmware(args, build, scene, font)
        return
    curves = None
    bitstream = BITSTREAM
    if args.scene_radii:
        layout = RDC2_CURVES if args.rdc2_static else RDC1_CURVES
        curves = compile_curve_scene(scene, font, layout=layout,
                                     left_step=layout.max_left_step if args.rdc2_static else None)
        if args.rdc2_static:
            verify_composition_budget(scene, font)
        image, entrants, peak = curves.image, curves.entrants, curves.peak_pending
        bitstream = 'amber-components-scene-radii-1080p60-basys3'
        print(f'Radii {curves.radii}, {curves.pair_count} profile pairs, '
              f'{curves.geometry_clocks} geometry clocks per row', flush=True)
    else:
        for shape in scene['shapes']:
            if shape.get('radius'):
                shape['radius'] = 8 if min(shape['w'], shape['h']) >= 16 else 0
        image, entrants, peak = compile_fixed_scene(scene, font)
        if peak > 8:
            raise ValueError(f'Scene needs {peak} pending edges, the prototype fits eight')
    entry = stage_capture(args.output, image, entrants, font, simulation=simulation, curves=curves, boot_write=args.boot_curves, flash_write=args.flash_curves, scene=scene, boot_descriptors=args.boot_descriptors, flash_descriptors=args.flash_descriptors, flash_codepoints=args.flash_codepoints, flash_palette=args.flash_palette, flash_entrants=args.flash_entrants, flash_all=args.flash_all, curve_version=2 if args.rdc2_static else 1)
    print(f'{len(entrants)} entrant endpoints, peak frontier {peak} → {entry}', flush=True)
    if args.action == 'prepare':
        return
    build.mkdir(parents=True, exist_ok=False)
    if args.rdc2_static:
        (build/'rdc2-static-scene.json').write_text(json.dumps(dict(
            version=2, text_count=len(image.texts), verified_curve_boot=args.boot_curves, verified_curve_flash=args.flash_curves), indent=2)+'\n')
    if curves is not None:
        (build/'scene-radii.json').write_text(json.dumps(dict(
            radii=curves.radii, pairs=curves.pair_count, peak_pending=peak,
            max_left_step=curves.max_left_step, geometry_clocks=curves.geometry_clocks),
            indent=2)+'\n')
    if args.flash_entrants or args.flash_all:
        (build/'entrant-boot.json').write_text('{}\n')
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
        run_board(build, entry, args.seed, bitstream, buffer_bram_inputs=args.buffer_bram_inputs)


if __name__ == '__main__':
    main()
