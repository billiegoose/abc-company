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


VGA_TARGETS = frozenset({
    'fpgatool/vga-480p-bars',
    'fpgatool/vga-600p-bars',
    'fpgatool/vga-720p-bars',
    'fpgatool/vga-1080p-bars',
})


NATIVE = {
    'vga-compiler-elaboration': (VGA_TARGETS, ['discover', '-s', 'tests', '-p', 'test_vga_compiler.py', '-v']),
    'vga-pixel-clock-native': (VGA_TARGETS, ['discover', '-s', 'tests', '-p', 'test_pixel_clock.py', '-v']),
    'vga-test-bars-native': (VGA_TARGETS, ['discover', '-s', 'tests', '-p', 'test_vga_test_bars.py', '-v']),
    'raster-runtime-font-native': ('raster-engine/runtime', ['fpga.test_runtime_font.RuntimeFontTests', 'fpga.test_font_ram_commit.FontRamCommitTests']),
    'raster-runtime-scene-native': ('raster-engine/runtime', ['fpga.test_scene_reload.ReloadAcknowledgementTests', 'fpga.test_scene_reload.SceneReloadTests', 'fpga.test_staged_rounded_assets.StagedRoundedAssetTests']),
}


# Reviewed explicit method identities: changes to the selected suites require
# a corresponding review of this contract. Do not import hardware test modules
# in the host verifier (their native dependencies live in the pinned container).
NATIVE_METHODS = {
    'vga-compiler-elaboration': {'test_vga_compiler.VgaCompilerTests': ('test_all_pattern_consumers_elaborate',)},
    'vga-pixel-clock-native': {'test_pixel_clock.PixelClockTests': ('test_hardware_proven_1080p_ratios', 'test_720p_60hz_pixel_clock', 'test_other_integer_pixel_rates', 'test_invalid_input_frequencies', 'test_empty_chain_rejected', 'test_invalid_dividers_rejected', 'test_invalid_vco_rejected', 'test_stage_two_is_validated_against_stage_one_output', 'test_output_too_fast_rejected', 'test_phase_detector_too_fast_rejected')},
    'vga-test-bars-native': {
        'test_vga_test_bars.VgaTestBarsTests': (
            'test_seven_even_bars_in_color_order', 'test_640_bar_boundaries_are_unchanged',
            'test_blanking_and_sync_passthrough', 'test_marker_edges_and_center_x',
            'test_factories_do_not_share_dimensions', 'test_invalid_geometry_rejected'),
    },
    'raster-runtime-font-native': {
        'fpga.test_runtime_font.RuntimeFontTests': (
            'test_boot_and_relocated_font', 'test_invalid_candidate_does_not_overwrite_active_font'),
        'fpga.test_font_ram_commit.FontRamCommitTests': (
            'test_cold_boot_and_compatible_hot_replacement', 'test_incompatible_candidate_never_retires',
            'test_wrong_response_address_fails_closed', 'test_missing_response_fails_closed'),
    },
    'raster-runtime-scene-native': {
        'fpga.test_scene_reload.ReloadAcknowledgementTests': (
            'test_mailbox_waits_for_both_clients_and_counts_one_activation',),
        'fpga.test_scene_reload.SceneReloadTests': (
            'test_scene_length_mismatch_rejected_before_any_scene_writes', 'test_boot_selective_reload_and_preflight_failure'),
        'fpga.test_staged_rounded_assets.StagedRoundedAssetTests': (
            'test_single_flash_pass_and_maximum_length_vbi_commit', 'test_noop_and_bad_candidate_keep_old_scene',
            'test_ram_consumer_rejects_wrong_response_address_before_copy'),
    },
}


def native_ids(check):
    return {cls+'.'+method for cls, methods in NATIVE_METHODS[check].items() for method in methods}


def native_target_matches(recipe, check):
    target, _ = NATIVE[check]
    return recipe.id == target if isinstance(target, str) else recipe.id in target


def native_invocation(tool, recipe, check):
    target, names = NATIVE[check]
    require(native_target_matches(recipe, check), f'{check} is not registered for {recipe.id}')
    root = tool.ROOT
    if recipe.owner == 'fpgatool':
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


def unittest_evidence(text, expected):
    """Require every registered test to finish exactly once in verbose output.

    unittest writes the header before calling a test; diagnostics may therefore
    intervene between the ellipsis and the standalone completion marker.
    """
    successful_transcript(text)
    completed = set()
    pending = None
    summary = False
    final = False
    for line in text.splitlines():
        header = re.match(r'^(test_\w+) \(([\w.]+)\) \.\.\.(.*)$', line)
        if header:
            method, identity, tail = header.groups()
            require(not summary and pending is None and identity.rsplit('.',1)[-1] == method and identity in expected and identity not in completed,
                    'unexpected, duplicate or incomplete native test identity')
            pending = identity
            if tail.strip() == 'ok':
                completed.add(pending); pending = None
            elif re.match(r'^\s*(?:FAIL|ERROR|skipped|expected failure|unexpected success)\b', tail):
                raise QualificationError('native test did not pass')
            continue
        if line.strip() == 'ok':
            require(not summary and pending is not None, 'unmatched native completion marker')
            completed.add(pending); pending = None
            continue
        count = re.match(r'^Ran (\d+) tests? in ', line)
        if count:
            require(not summary and pending is None and completed == expected and int(count[1]) == len(expected), 'incomplete native suite or inconsistent test count')
            summary = True
            continue
        if re.match(r'^OK(?:\s|$)', line):
            require(summary and not final and line.strip() == 'OK', 'invalid native test verdict')
            final = True
        elif re.match(r'^test_\w+ \(', line) or re.match(r'^\s*\.\.\. (?:FAIL|ERROR|skipped|expected failure|unexpected success)', line):
            raise QualificationError('incomplete or unsuccessful native result')
    require(bool(expected) and summary and final and completed == expected and pending is None, 'missing successful complete native suite evidence')
    return {'tests': len(completed)}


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


def validate_evidence(tool, recipe, check, directory, row, verify_file):
    """Validate the same mandatory evidence at execution and every reuse."""
    import math
    from recipes import relative_path
    require(isinstance(row, dict) and {'kind', 'log', 'argv'} <= row.keys(), 'incomplete behavioral adapter evidence')
    require(isinstance(row['argv'], list) and bool(row['argv']) and all(isinstance(x,str) and x for x in row['argv']), 'missing behavioral invocation')
    log = verify_file(directory, row['log'])
    require(log == directory/(check+'.log'), 'wrong behavioral log identity')
    text = log.read_text(errors='replace')
    successful_transcript(text)
    common = {'kind','log','argv','status'}
    if check in NATIVE and native_target_matches(recipe, check):
        require(row['kind'] == 'native' and set(row) - common == {'tests'}, 'incomplete native evidence schema')
        argv, _ = native_invocation(tool, recipe, check)
        require(row['argv'] == normalized_argv(tool, argv), 'native invocation differs from registered suite')
        require(type(row['tests']) is int and row['tests'] == unittest_evidence(text, native_ids(check))['tests'], 'native test count differs from transcript')
    elif check == 'raster-runtime-exact-hdl' and recipe.id == 'raster-engine/runtime':
        keys = {'writes','frames','black_frames','pixels'}
        require(row['kind'] == 'hdl' and set(row)-common == keys|{'evidence_root','verifier_log'}, 'incomplete exact HDL evidence schema')
        metrics = scene_metrics(text)
        require(all(type(row[k]) is int and row[k] == metrics[k] for k in keys), 'exact HDL metrics differ from transcript')
        root = tool.BUILD_ROOT/relative_path(row['evidence_root'])
        require(root == tool.BUILD_ROOT/'basys3'/(directory.name+'_hdl'), 'wrong HDL evidence root')
        verifier = verify_file(root,row['verifier_log'])
        require(verifier == root/'reload-cycle.log' and scene_metrics(verifier.read_text(errors='replace')) == metrics, 'HDL verifier transcript differs')
    elif check == 'uart-text-hdl-capture' and recipe.id == 'fpgatool/uart-text-capture' and recipe.backend == 'fpgatool-hdl':
        require(row['kind'] == 'hdl' and set(row)-common == {'assertion','capture','evidence'}, 'incomplete capture HDL evidence schema')
        require(row['assertion'] == 'four complete frames, final frame differs from no-UART control; not exact text comparison', 'incorrect HDL capture assertion')
        require(isinstance(row['evidence'],list) and len(row['evidence']) == 5, 'missing HDL capture artifacts')
        paths = {verify_file(directory, artifact).relative_to(directory).as_posix() for artifact in row['evidence']}
        require(paths == {'capture.json','frame.png','pixel-check.json','control/frame.png','control/capture.json'}, 'incorrect HDL capture artifacts')
        capture = json.loads((directory/'capture.json').read_text())
        control = json.loads((directory/'control/capture.json').read_text())
        for c in (capture,control):
            require(c.get('backend') == 'hdl' and all(type(c.get(k)) is int and c[k] == v for k,v in {'frames':4,'width':1920,'height':1080}.items()) and type(c.get('elapsed_seconds')) in (int,float) and math.isfinite(c['elapsed_seconds']) and c['elapsed_seconds'] > 0, 'incomplete HDL capture metrics')
        require(capture == row['capture'] and len(re.findall(r'^Captured 4 frame\(s\): ',text,re.M)) == 2, 'capture metrics or execution transcript differ')
        pixels = json.loads((directory/'pixel-check.json').read_text())
        actual = capture_metrics(directory)
        require(pixels == actual and actual['colors'] >= 2 and actual['blank_colors'] == 1 and 0 < actual['changed_pixels'] <= 1920*1080, 'capture pixel evidence differs or lacks visible stimulus')
    else:
        raise QualificationError(f'unsupported behavioral check: {recipe.id}/{check}')


def run_check(tool, recipe, check, directory):
    root = tool.ROOT
    workspace = root.parent.parent
    raster = workspace/'projects/raster-engine'
    log = directory/(check+'.log')
    if check in NATIVE:
        argv, cwd = native_invocation(tool, recipe, check)
        result = {'kind': 'native', **unittest_evidence(execute(argv, cwd, log), native_ids(check))}
    elif check == 'raster-runtime-exact-hdl' and recipe.id == 'raster-engine/runtime':
        name = directory.name + '_hdl'
        argv = [sys.executable, str(raster/'scripts/verify_runtime_scene_reload.py'), name]
        text = execute(argv, raster, log)
        metrics = scene_metrics(text)
        evidence = tool.BUILD_ROOT/'basys3'/name
        if not evidence.is_dir() or not (evidence/'reload-cycle.log').is_file():
            raise QualificationError('missing retained HDL verifier output')
        result = {'kind': 'hdl', **metrics,
                  'evidence_root': evidence.relative_to(tool.BUILD_ROOT).as_posix(), 'verifier_log': file_identity(evidence/'reload-cycle.log', evidence)}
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
    recipe = discover_recipes().resolve('fpgatool/uart-text-capture')
    args = Namespace(source=str(recipe.entry), no_open=True, frames=4, cycles=100_000_000,
                     uart_file=str(recipe.qualification.fixtures[0]), uart_baud=115200, screenshot=None)
    binary = compiled.build(recipe.entry, tool.ensure_pipelinec())
    compiled.launch(binary, args, Path(sys.argv[2]))
    control = Namespace(**vars(args))
    control.uart_file = None
    compiled.launch(binary, control, Path(sys.argv[2])/'control')

    directory = Path(sys.argv[2])
    (directory/'pixel-check.json').write_text(json.dumps(capture_metrics(directory)))
