#!/usr/bin/env python3
"""Run all Raster checks, separating host software and pinned native hardware."""
import argparse
from pathlib import Path
import subprocess
import sys
import unittest

PROJECT = Path(__file__).resolve().parents[1]
WORKSPACE = PROJECT.parent.parent
TOOL = WORKSPACE / 'platform/fpgatool'
SOFTWARE = ['test_binary_text', 'test_engine', 'test_resolution',
            'test_x_program_analysis', 'test_demand_curve_compile', 'test_rounded_format_v2', 'test_rounded_pixel_reference', 'test_workspace', 'fpga.test_image',
            'fpga.test_scene_compile', 'fpga.test_font_v2.FontV2Tests', 'fpga.test_demand', 'fpga.test_demand_compile', 'fpga.test_program_assets']
HARDWARE = ['fpga.test_hardware.HardwareTests', 'fpga.test_pingpong.PingPongTests',
            'fpga.test_scene_hardware.SceneHardwareTests',
            'fpga.test_font_v2.FontV2HardwareTests',
            'fpga.test_scene_reload.ReloadAcknowledgementTests',
            'fpga.test_scene_reload.SceneReloadTests',
            'fpga.test_runtime_font.RuntimeFontTests',
            'fpga.test_font_ram_commit.FontRamCommitTests',
            'fpga.test_demand_text.DemandTextHardwareTests',
            'fpga.test_demand_x.DemandXHardwareTests',
            'fpga.test_demand_y.DemandYHardwareTests',
            'fpga.test_demand_producer.DemandProducerHardwareTests',
            'fpga.test_demand_pixels.DemandPixelHardwareTests',
            'fpga.test_demand_engine.DemandEngineHardwareTests',
            'fpga.test_demand_loader.DemandLoaderHardwareTests',
            'fpga.test_demand_assets.DemandAssetHardwareTests',
            'fpga.test_demand_assets.RoundedAssetHardwareTests',
            'fpga.test_staged_rounded_assets.StagedRoundedAssetTests',
            'fpga.test_geometry_memory.GeometryMemoryHardwareTests',
            'fpga.test_geometry_memory.CurveCheckHardwareTests',
            'fpga.test_geometry_memory.DescriptorBootHardwareTests',
            'fpga.test_demand_assets.FlashCurveAssetHardwareTests',
            'fpga.test_demand_assets.FlashDescriptorAssetHardwareTests',
            'fpga.test_demand_codepoint_boot.CodepointBootHardwareTests',
            'fpga.test_demand_codepoint_boot.CodepointAssetHardwareTests',
            'fpga.test_demand_palette_boot.PaletteBootHardwareTests',
            'fpga.test_demand_entrant_boot.EntrantBootHardwareTests',
            'fpga.test_demand_entrant_boot.EntrantAssetHardwareTests',
            'fpga.test_geometry_memory.DescriptorFlashHardwareTests',
            'fpga.test_demand_font36.PackedFontTests', 'fpga.test_demand_font36.PackedGlyphTests',
            'fpga.test_rounded_faults.RoundedFaultHardwareTests']
# These tests exercise the maintained overlay, not the common legacy package.
OVERLAY_HARDWARE = ['fpga.test_moving_scanout.MovingScanoutHardwareTests']


def selected_tests(requested, registered):
    return [name for name in requested if any(name == test or name.startswith(test+'.')
                                               for test in registered)] if requested else registered


def run_suite(names):
    sys.path.insert(0, str(PROJECT))
    suite = unittest.defaultTestLoader.loadTestsFromNames(names)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if result.skipped:
        print('Raster checks require all selected tests to execute; skips are failures.', file=sys.stderr)
    return int(not result.wasSuccessful() or bool(result.skipped))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--software', action='store_true')
    modes.add_argument('--hardware', action='store_true')
    modes.add_argument('--native-child', action='store_true', help=argparse.SUPPRESS)
    modes.add_argument('--native-overlay-child', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--native-test', action='append', metavar='NAME')
    args = parser.parse_args()
    if args.native_test and not (args.hardware or args.native_child or args.native_overlay_child):
        parser.error('--native-test requires --hardware')
    if args.native_test and any(not any(name == test or name.startswith(test+'.') for test in HARDWARE + OVERLAY_HARDWARE) for name in args.native_test):
        parser.error('--native-test must name a registered native test class or method')
    if args.native_overlay_child:
        sys.path.insert(0, str(PROJECT))
        import fpga
        fpga.__path__.insert(0, str(PROJECT / 'firmware/fpga'))
    if args.native_child or args.native_overlay_child:
        from functools import lru_cache
        import pypeline as p
        p.make_uint_t = lru_cache(maxsize=None)(p.make_uint_t)
        p.make_int_t = lru_cache(maxsize=None)(p.make_int_t)
        if args.native_overlay_child:
            names = selected_tests(args.native_test, OVERLAY_HARDWARE)
            if not names or (args.native_test and len(names) != len(args.native_test)):
                parser.error('overlay child requires registered overlay tests')
            return run_suite(names)
        common = selected_tests(args.native_test, HARDWARE)
        overlay = selected_tests(args.native_test, OVERLAY_HARDWARE)
        if common and run_suite(common):
            return 1
        if overlay:
            # Fresh interpreter: do not reuse imported common FPGA modules or
            # native simulator state when switching to the production overlay.
            cmd = [sys.executable, str(Path(__file__).resolve()), '--native-overlay-child']
            for name in overlay:
                cmd.extend(['--native-test', name])
            return subprocess.call(cmd)
        return 0
    if not args.hardware:
        subprocess.run(['bun', 'test'], cwd=PROJECT, check=True)
        # The native suite below runs in another process/environment.
        if run_suite(SOFTWARE):
            return 1
    if not args.software:
        fixture = PROJECT/'fpga/build/demand-amber-compiled.json'
        fixture.parent.mkdir(parents=True, exist_ok=True)
        script = ('import {compileScene} from "./scene-model.js"; '
                  'console.log(JSON.stringify(compileScene(await Bun.file("scenes/amber-components.json").json())))')
        fixture.write_text(subprocess.check_output(['bun', '-e', script], cwd=PROJECT, text=True))
        sys.path.insert(0, str(TOOL))
        import fpgatool
        fpgatool.ensure_podman()
        fpgatool.ensure_nix_volume()
        compiler = fpgatool.ensure_pipelinec()
        runtime = fpgatool.prepare_native_runtime(compiler)
        paths = [str(Path('/workspace') / runtime.relative_to(TOOL)),
                 '/opt/PipelineC/src', '/opt/PipelineC/include/pypeline',
                 '/workspace/examples', '/anana/hardware/python', '/anana/hardware/boards/basys3/python', '/anana/projects/anana-i', '/workspace', '/anana/projects/raster-engine']
        cmd = fpgatool.podman_base(pipelinec_dir=compiler)
        cmd[-1:-1] = ['-v', str(WORKSPACE) + ':/anana:ro',
                      '--env', 'PYTHONPATH=' + ':'.join(paths),
                      '--env', 'PYPELINE_SIM_SOFT_OPS=none']
        cmd += ['nix', '--extra-experimental-features', 'nix-command flakes',
                'develop', 'path:/opt/fpgatool-toolchain#simulation', '--command',
                'python3', '/anana/projects/raster-engine/scripts/test.py', '--native-child']
        for name in args.native_test or ():
            cmd.extend(['--native-test', name])
        return subprocess.call(cmd)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode)
