"""Reviewed software-only qualification adapters, selected by stable IDs."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from build_manifest import file_identity


class QualificationError(ValueError):
    pass


NATIVE = {
    'vga-test-bars-native': ('fpgatool/vga-1080p-bars', ['discover', '-s', 'tests', '-p', 'test_vga_test_bars.py', '-v']),
    'raster-runtime-font-native': ('raster-engine/runtime', ['fpga.test_runtime_font.RuntimeFontTests', 'fpga.test_font_ram_commit.FontRamCommitTests']),
    'raster-runtime-scene-native': ('raster-engine/runtime', ['fpga.test_scene_reload.ReloadAcknowledgementTests', 'fpga.test_scene_reload.SceneReloadTests', 'fpga.test_staged_rounded_assets.StagedRoundedAssetTests']),
}


def execute(argv, cwd, log):
    env = dict(os.environ)
    env.pop('FPGATOOL_FONT_RELOAD_CAPTURE', None)
    env.pop('FPGATOOL_CAPTURE_JTAG_VCD', None)
    env.pop('FPGATOOL_SIM_UART_FILE', None)
    env.pop('FPGATOOL_SIM_UART_BAUD', None)
    with log.open('x') as stream:
        subprocess.run(argv, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT, check=True)
    return log.read_text(errors='replace')


def unittest_evidence(text):
    counts = re.findall(r'^Ran (\d+) tests? in ', text, re.M)
    if len(counts) != 1 or int(counts[0]) == 0 or not re.search(r'^OK\s*$', text, re.M) or re.search(r'\.\.\. (?:skipped|expected failure|unexpected success)\b', text):
        raise QualificationError('missing successful, non-skipped unittest evidence')
    return {'tests': int(counts[0])}


def run_check(tool, recipe, check, directory):
    root = tool.ROOT
    workspace = root.parent.parent
    raster = workspace/'projects/raster-engine'
    log = directory/(check+'.log')
    if check in NATIVE:
        target, names = NATIVE[check]
        if recipe.id != target:
            raise QualificationError(f'{check} is not registered for {recipe.id}')
        if recipe.owner == 'fpgatool':
            argv, cwd = [str(root/'test.sh'), *names], root
        else:
            argv, cwd = [sys.executable, str(raster/'scripts/test.py'), '--hardware'], raster
            for name in names:
                argv.extend(['--native-test', name])
        result = {'kind': 'native', **unittest_evidence(execute(argv, cwd, log))}
    elif check == 'raster-runtime-exact-hdl' and recipe.id == 'raster-engine/runtime':
        name = directory.name + '_hdl'
        argv = [sys.executable, str(raster/'scripts/verify_runtime_scene_reload.py'), name]
        text = execute(argv, raster, log)
        match = re.search(r'PASS: unchanged digest control, four actual replacements, (\d+) verified ordered asset writes including boot, (\d+) exact admitted frames, (\d+) black frames, (\d+) verified active pixels, no faults', text)
        if not match or 'PASS: unchanged font: 1024 cold writes, one publication, zero post-boot active/staging writes' not in text:
            raise QualificationError('missing exact scene/font HDL assertions')
        writes, frames, black, pixels = map(int, match.groups())
        if not writes or frames < 21 or pixels != (frames+black)*1920*1080:
            raise QualificationError('incomplete exact HDL metrics')
        evidence = tool.BUILD_ROOT/'basys3'/name
        if not evidence.is_dir() or not (evidence/'reload-cycle.log').is_file():
            raise QualificationError('missing retained HDL verifier output')
        result = {'kind': 'hdl', 'writes': writes, 'frames': frames, 'black_frames': black, 'pixels': pixels,
                  'evidence_root': evidence.relative_to(root).as_posix(), 'verifier_log': file_identity(evidence/'reload-cycle.log', evidence)}
    elif check == 'uart-text-hdl-capture' and recipe.id == 'fpgatool/uart-text-capture' and recipe.backend == 'fpgatool-hdl':
        argv = [str(root/'.venv/bin/python'), str(Path(__file__).resolve()), '--uart-capture', str(directory)]
        execute(argv, root, log)
        capture = json.loads((directory/'capture.json').read_text())
        image = directory/'frame.png'
        control = json.loads((directory/'control/capture.json').read_text())
        if any(control.get(k) != capture.get(k) for k in ('backend', 'frames', 'width', 'height')):
            raise QualificationError('incomplete no-UART HDL control capture')
        pixels = json.loads((directory/'pixel-check.json').read_text())
        if capture.get('backend') != 'hdl' or capture.get('frames') != 4 or (capture.get('width'), capture.get('height')) != (1920, 1080):
            raise QualificationError('missing complete 1080p HDL capture')
        if pixels['size'] != [1920, 1080] or pixels['colors'] < 2 or pixels['blank_colors'] != 1 or pixels['changed_pixels'] <= 0:
            raise QualificationError('no visible pattern in capture')
        result = {'kind': 'hdl', 'assertion': 'four complete frames, final frame differs from no-UART control; not exact text comparison',
                  'capture': capture, 'evidence': [file_identity(p, directory) for p in (directory/'capture.json', image, directory/'pixel-check.json', directory/'control/frame.png', directory/'control/capture.json')]}
    else:
        raise QualificationError(f'unsupported behavioral check: {recipe.id}/{check}')
    result['argv'] = [str(arg).replace(str(workspace), '${WORKSPACE}') for arg in argv]
    result['log'] = file_identity(log, directory)
    return result


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] != '--uart-capture':
        raise SystemExit('internal UART capture adapter only')
    from argparse import Namespace
    import fpgatool as tool
    from recipes import discover_recipes
    from simulation import compiled
    recipe = discover_recipes().resolve('fpgatool/uart-text-capture')
    args = Namespace(source=str(recipe.entry), no_open=True, frames=4, cycles=100_000_000,
                     uart_file=str(recipe.qualification.fixtures[0]), uart_baud=115200, screenshot=None)
    binary = compiled.build(recipe.entry, tool.ensure_pipelinec())
    compiled.launch(binary, args, Path(sys.argv[2]))
    control = Namespace(**vars(args))
    control.uart_file = None
    compiled.launch(binary, control, Path(sys.argv[2])/'control')

    from PIL import Image, ImageChops
    directory = Path(sys.argv[2])
    with Image.open(directory/'frame.png') as stimulated, Image.open(directory/'control/frame.png') as blank:
        frame, control = stimulated.convert('RGB'), blank.convert('RGB')
        difference = ImageChops.difference(frame, control)
        changed = sum(n for n, color in difference.getcolors(maxcolors=1920*1080) if color != (0,0,0))
        (directory/'pixel-check.json').write_text(json.dumps({'size': list(frame.size), 'colors': len(frame.getcolors(maxcolors=1920*1080) or []), 'blank_colors': len(control.getcolors(maxcolors=1920*1080) or []), 'changed_pixels': changed}))
