"""Reviewed software-only qualification adapters, selected by stable IDs."""
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

from build_manifest import file_identity


class QualificationError(ValueError):
    pass


VGA_TARGETS = frozenset({
    'examples/vga-480p-bars',
    'examples/vga-600p-bars',
    'examples/vga-720p-bars',
    'examples/vga-1080p-bars',
})


NATIVE = {
    'vga-compiler-elaboration': (VGA_TARGETS, ['discover', '-s', 'tests', '-p', 'test_vga_compiler.py', '-v']),
    'vga-pixel-clock-native': (VGA_TARGETS, ['discover', '-s', 'tests', '-p', 'test_pixel_clock.py', '-v']),
    'vga-test-bars-native': (VGA_TARGETS, ['discover', '-s', 'tests', '-p', 'test_vga_test_bars.py', '-v']),
    'blink-native': (frozenset({'examples/blink', 'examples/blink-vivado'}), ['-v', 'test_peripheral_demos.BlinkTests']),
    'led-chaser-native': ('fpgatool/led-chaser', ['-v', 'test_peripheral_demos.ChaserTests']),
    'uart-echo-native': ('fpgatool/uart-echo', ['-v', 'test_peripheral_demos.UartEchoTests']),
    'mouse-demo-native': ('fpgatool/mouse-demo', ['-v', 'test_mouse_video.MouseVideoTests']),
    'fault-reporter-native': ('fpgatool/fault-reporter-demo', ['-v', 'test_fault_reporter.FaultReporterTests']),
    'raster-runtime-font-native': ('raster-engine/runtime', ['fpga.test_runtime_font.RuntimeFontTests', 'fpga.test_font_ram_commit.FontRamCommitTests']),
    'raster-runtime-scene-native': ('raster-engine/runtime', ['fpga.test_scene_reload.ReloadAcknowledgementTests', 'fpga.test_scene_reload.SceneReloadTests', 'fpga.test_staged_rounded_assets.StagedRoundedAssetTests']),
}


NATIVE.update({'uart-font-legacy-binary-native': ('fpgatool/uart-font-binary',
                                    ['discover',
                                     '-s',
                                     'tests',
                                     '-p',
                                     'test_qualify_uart_legacy_binary.py',
                                     '-v']),
 'uart-font-legacy-aa-native': ('fpgatool/uart-font-aa',
                                ['discover', '-s', 'tests', '-p', 'test_qualify_uart_legacy_aa.py', '-v']),
 'uart-font-rfv2-native': ('fpgatool/uart-font-rfv2',
                           ['discover', '-s', 'tests', '-p', 'test_qualify_uart_rfv2.py', '-v']),
 'uart-font-rfv2-packed-native': ('fpgatool/uart-font-rfv2-packed',
                                  ['discover',
                                   '-s',
                                   'tests',
                                   '-p',
                                   'test_qualify_uart_rfv2_packed.py',
                                   '-v'])})


# Keep the reviewed historical test suites, bound to the current target IDs.
_FLASH_READ_TESTS = ['test_flash_transport_qualification.FlashTransportTests',
                     'test_flash_transport_qualification.FlashDiagnosticTests']
_FLASH_VARIANTS = ('spi-read', 'spi-write', 'dspi-read', 'qspi-read', 'qspi-write')
for _variant in _FLASH_VARIANTS:
    _tests = (['test_flash_write_demos.FlashWriteDemoTests'] if _variant.endswith('-write') else []) + _FLASH_READ_TESTS
    NATIVE['flash-' + _variant + '-native'] = ('examples/flash-' + _variant, ['-v', *_tests])
NATIVE['flash-compiler-elaboration'] = (
    frozenset('examples/flash-' + variant for variant in _FLASH_VARIANTS),
    ['-v', 'test_flash_demo_compiler.FlashDemoCompilerTests', 'test_qspi_pad_binding.QspiPadBindingTests'])


def native_target_matches(recipe, check):
    target, _ = NATIVE[check]
    return recipe.id == target if isinstance(target, str) else recipe.id in target


def native_invocation(tool, recipe, check):
    target, names = NATIVE[check]
    require(native_target_matches(recipe, check), f'{check} is not registered for {recipe.id}')
    root = tool.ROOT
    if recipe.owner in ('fpgatool', 'examples', 'tests/regression-suite'):
        return [str(root/'test.sh'), *names], root
    raster = root.parent.parent/'projects/raster-engine'
    argv = [sys.executable, str(raster/'scripts/test.py'), '--hardware']
    for name in names:
        argv.extend(['--native-test', name])
    return argv, raster


def normalized_argv(tool, argv):
    return [str(arg).replace(str(tool.ROOT.parent.parent), '${WORKSPACE}') for arg in argv]


def execute(argv, cwd, log):
    env = dict(os.environ)
    env.pop('FPGATOOL_FONT_RELOAD_CAPTURE', None)
    env.pop('FPGATOOL_CAPTURE_JTAG_VCD', None)
    env.pop('FPGATOOL_SIM_UART_FILE', None)
    env.pop('FPGATOOL_SIM_UART_BAUD', None)
    with log.open('x') as stream:
        subprocess.run(argv, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT, check=True)
    return log.read_text(errors='replace')


def require(condition, message):
    if not condition:
        raise QualificationError(message)


def successful_transcript(text):
    require(not re.search(r'(?im)^\s*(?:FAILED\b|FAIL:|ERROR:|FATAL:|Traceback \(most recent call last\))', text),
            'failure transcript cannot qualify')


def unittest_evidence(text):
    """A successful nonempty unittest run, with no skipped or expected failures."""
    successful_transcript(text)
    summaries = re.findall(r'^Ran (\d+) tests? in .+$\n\s*OK\s*$', text, re.M)
    require(len(summaries) == 1 and int(summaries[0]) > 0, 'missing successful nonempty native suite')
    return {'tests': int(summaries[0])}


def scene_metrics(text):
    successful_transcript(text)
    matches = re.findall(r'^PASS: unchanged digest control, four actual replacements, (\d+) verified ordered asset writes including boot, (\d+) exact admitted frames, (\d+) black frames, (\d+) verified active pixels, no faults$', text, re.M)
    font = 'PASS: unchanged font: 1024 cold writes, one publication, zero post-boot active/staging writes'
    require(len(matches) == 1 and text.splitlines().count(font) == 1, 'missing exact scene/font HDL assertions')
    writes, frames, black, pixels = map(int, matches[0])
    require(writes > 0 and frames >= 21 and black <= 2 and pixels == (frames+black)*1920*1080, 'incomplete exact HDL metrics')
    return dict(writes=writes, frames=frames, black_frames=black, pixels=pixels)


def capture_metrics(directory):
    from PIL import Image, ImageChops
    with Image.open(directory/'frame.png') as stimulated, Image.open(directory/'control/frame.png') as blank:
        frame, control = stimulated.convert('RGB'), blank.convert('RGB')
        require(frame.size == control.size == (1920,1080), 'incorrect HDL frame dimensions')
        difference = ImageChops.difference(frame, control)
        changed = sum(n for n, color in difference.getcolors(maxcolors=1920*1080) if color != (0,0,0))
        return {'size': list(frame.size), 'colors': len(frame.getcolors(maxcolors=1920*1080) or []), 'blank_colors': len(control.getcolors(maxcolors=1920*1080) or []), 'changed_pixels': changed}


def run_check(tool, recipe, check, directory, *, build=None):
    root = tool.ROOT
    workspace = root.parent.parent
    raster = workspace/'projects/raster-engine'
    log = directory/(check+'.log')
    if (check, recipe.id) in {('kitchen-sink-composed', 'fpgatool/kitchen-sink-composed'), ('user-io-linked', 'fpgatool/led-chaser')}:
        from nix_targets import machine_behavior
        proof = machine_behavior(tool, recipe, build)
        with log.open('x') as stream:
            json.dump(proof, stream, sort_keys=True)
            stream.write('\n')
        argv = ['nix', 'verify-retained-composed-behavior' if check == 'kitchen-sink-composed' else 'verify-retained-user-io-behavior']
        result = {'kind':'nix-hdl', 'proof':proof}
    elif check == 'parity-exact-rtl':
        from nix_targets import PARITY_TARGETS, PARITY_OPENXC7
        from qualification import build_evidence
        from pypeline_parity import fixture_result
        require(recipe.id in PARITY_TARGETS and isinstance(build, dict) and build.get('status') == 'passed',
                'parity behavior requires a verified Nix build')
        manifest = Path(build['manifest_location'])
        _, verified = build_evidence(tool, recipe, manifest)
        require(all(build.get(k) == v for k, v in verified.items()), 'parity build evidence differs')
        if recipe.id in PARITY_OPENXC7:
            proof = verified['nix']['behavior_result']
        else:
            from qualification import verify_file
            reports = {r['path']: r for r in verified['implementation_reports']}
            rtl_log = verify_file(manifest.parent, reports['verify-rtl.log'])
            proof = dict(fixture_result(rtl_log.read_text(), verified['metrics']['compiler_timing']),
                         log_sha256=reports['verify-rtl.log']['sha256'],
                         elaboration_sha256=reports['nix/elaborate/stage-manifest.json']['sha256'])
        with log.open('x') as stream:
            json.dump(proof, stream, sort_keys=True)
            stream.write('\n')
        argv = ['nix', 'verify-retained-parity-exact-rtl']
        result = {'kind': 'nix-hdl', 'proof': proof}
    elif check in NATIVE:
        argv, cwd = native_invocation(tool, recipe, check)
        result = {'kind': 'native', **unittest_evidence(execute(argv, cwd, log))}
    elif check == 'raster-runtime-exact-hdl' and recipe.id == 'raster-engine/runtime':
        name = directory.name + '_hdl'
        argv = [sys.executable, str(raster/'scripts/verify_runtime_scene_reload.py'), name]
        text = execute(argv, raster, log)
        metrics = scene_metrics(text)
        evidence = tool.BUILD_ROOT/'basys3'/name
        if not evidence.is_dir() or not (evidence/'reload-cycle.log').is_file():
            raise QualificationError('missing retained HDL verifier output')
        require(scene_metrics((evidence/'reload-cycle.log').read_text(errors='replace')) == metrics, 'HDL verifier transcript differs')
        result = {'kind': 'hdl', **metrics,
                  'evidence_root': evidence.relative_to(tool.BUILD_ROOT).as_posix(), 'verifier_log': file_identity(evidence/'reload-cycle.log', evidence)}
    elif check == 'uart-text-hdl-capture' and recipe.id == 'tests/uart-text-capture' and recipe.backend == 'fpgatool-hdl':
        argv = [str(root/'.venv/bin/python'), str(Path(__file__).resolve()), '--uart-capture', str(directory)]
        text = execute(argv, root, log)
        successful_transcript(text)
        require(len(re.findall(r'^Captured 4 frame\(s\): ', text, re.M)) == 2, 'incomplete HDL capture transcript')
        capture = json.loads((directory/'capture.json').read_text())
        image = directory/'frame.png'
        control = json.loads((directory/'control/capture.json').read_text())
        if any(control.get(k) != capture.get(k) for k in ('backend', 'frames', 'width', 'height')):
            raise QualificationError('incomplete no-UART HDL control capture')
        pixels = capture_metrics(directory)
        require(pixels == json.loads((directory/'pixel-check.json').read_text()), 'capture pixel evidence differs')
        for result in (capture, control):
            require(result.get('backend') == 'hdl' and all(type(result.get(k)) is int and result[k] == v for k,v in {'frames':4,'width':1920,'height':1080}.items()) and type(result.get('elapsed_seconds')) in (int,float) and math.isfinite(result['elapsed_seconds']) and result['elapsed_seconds'] > 0, 'missing complete 1080p HDL capture')
        if pixels['size'] != [1920, 1080] or pixels['colors'] < 2 or pixels['blank_colors'] != 1 or pixels['changed_pixels'] <= 0:
            raise QualificationError('no visible pattern in capture')
        result = {'kind': 'hdl', 'assertion': 'four complete frames, final frame differs from no-UART control; not exact text comparison',
                  'capture': capture, 'evidence': [file_identity(p, directory) for p in (directory/'capture.json', image, directory/'pixel-check.json', directory/'control/frame.png', directory/'control/capture.json')]}
    else:
        raise QualificationError(f'unsupported behavioral check: {recipe.id}/{check}')
    result['argv'] = normalized_argv(tool, argv)
    result['log'] = file_identity(log, directory)
    return result


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] != '--uart-capture':
        raise SystemExit('internal UART capture adapter only')
    from argparse import Namespace
    import fpgatool as tool
    from recipes import discover_recipes
    from simulation import compiled
    recipe = discover_recipes().resolve('tests/uart-text-capture')
    args = Namespace(source=str(recipe.entry), no_open=True, frames=4, cycles=100_000_000,
                     uart_file=str(recipe.qualification.fixtures[0]), uart_baud=115200, screenshot=None)
    with compiled.operation() as admission:
        binary = compiled.build(recipe.entry, compiled.pinned_pipelinec(), admission=admission)
        compiled.launch(binary, args, Path(sys.argv[2]), admission=admission)
        control = Namespace(**vars(args))
        control.uart_file = None
        compiled.launch(binary, control, Path(sys.argv[2])/'control', admission=admission)

    directory = Path(sys.argv[2])
    (directory/'pixel-check.json').write_text(json.dumps(capture_metrics(directory)))
