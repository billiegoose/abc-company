"""Named target dispatch preserves the qualified raster implementation recipe."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import targets
import implementation
import fpgatool


class RasterBuildTargetTests(unittest.TestCase):
    def test_actual_stage_includes_font_metrics_catalog(self):
        project = ROOT.parent.parent / 'projects/raster-engine'
        script = """from pathlib import Path
import tempfile
from unittest.mock import patch
from fpga import tool
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root/'fpgatool.py').touch()
    (root/'examples').mkdir()
    with patch.object(tool, 'resolve_tool_root', return_value=root):
        _, staged = tool.stage('metrics_test')
    assert (staged/'scene-font-metrics.json').read_bytes() == (Path.cwd()/'scene-font-metrics.json').read_bytes()
"""
        subprocess.run([sys.executable, '-c', script], cwd=project, check=True)
        recipe = targets.discover_recipes().resolve('raster-engine')
        self.assertIn(project/'scene-font-metrics.json', recipe.inputs)

    def test_target_cli_accepts_named_recipe(self):
        args = fpgatool.parser().parse_args(['build', '--target', 'raster-engine'])
        self.assertEqual(args.target, 'raster-engine')
        self.assertIsNone(args.source)
        self.assertEqual(args.board, 'basys3')
        with mock.patch.object(sys, 'argv', ['fpga', 'build', '--target', 'raster-engine']), mock.patch.object(targets, 'build_target') as build:
            self.assertEqual(fpgatool.main(), 0)
            self.assertEqual(build.call_count, 1)
            self.assertEqual(build.call_args.args[1].target, 'raster-engine')

    def test_only_canonical_raster_target_remains(self):
        registry = targets.discover_recipes()
        self.assertEqual(registry.resolve('raster-engine').id, 'raster-engine/runtime')
        self.assertEqual(registry.resolve('raster-engine/runtime'), registry.resolve('raster-engine'))
        for obsolete in ('raster-engine-runtime-font', 'raster-engine-hot-font'):
            with self.subTest(target=obsolete):
                with self.assertRaises(SystemExit) as error:
                    fpgatool.parser().parse_args(['build', '--target', obsolete])
                self.assertEqual(error.exception.code, 2)

    def test_incompatible_cli_options_are_rejected(self):
        for args in (['build', 'examples/blink.py', '--target', 'raster-engine'],
                     ['build', '--target', 'raster-engine', '--comb'],
                     ['run', '--target', 'raster-engine'],
                     ['sim', '--target', 'raster-engine']):
            with self.subTest(args=args):
                result = subprocess.run([sys.executable, str(ROOT/'fpgatool.py'), *args], capture_output=True, text=True)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn('--target' if '--comb' not in args else '--comb', result.stderr)

    def test_existing_source_build_cli_unchanged(self):
        with mock.patch.object(sys, 'argv', ['fpga', 'build', 'examples/blink.py', '--comb']), mock.patch.object(fpgatool, 'cmd_build') as build:
            self.assertEqual(fpgatool.main(), 0)
            args = build.call_args.args[0]
            self.assertIsNone(args.target)
            self.assertEqual(args.source, 'examples/blink.py')
            self.assertTrue(args.comb)

    def test_target_requires_qualified_board(self):
        with mock.patch.object(fpgatool, 'run') as run:
            with self.assertRaisesRegex(fpgatool.FPGAToolError, 'recipe requires basys3'):
                targets.build_target(fpgatool, argparse.Namespace(target='raster-engine', board='other'))
            run.assert_not_called()

    def test_nonexecuting_recipes_do_not_prepare_or_build(self):
        for target, message in [('tests/uart-text-capture', 'simulation target')]:
            with self.subTest(target=target), mock.patch.object(fpgatool, 'run') as run:
                with self.assertRaisesRegex(fpgatool.FPGAToolError, message):
                    targets.build_target(fpgatool, argparse.Namespace(target=target, board='basys3'))
                run.assert_not_called()

    def test_unreviewed_preparation_script_is_rejected(self):
        from dataclasses import replace
        registry = targets.discover_recipes()
        recipe = registry.resolve('raster-engine')
        changed = replace(recipe, preparation=replace(recipe.preparation, script=ROOT/'examples/blink.py'))
        with mock.patch.object(targets, 'discover_recipes', return_value=replace(registry, recipes=(changed,))), mock.patch.object(fpgatool, 'run') as run:
            with self.assertRaisesRegex(fpgatool.FPGAToolError, 'not the reviewed entry point'):
                targets.build_legacy_target(fpgatool, argparse.Namespace(target='raster-engine', board='basys3'))
            run.assert_not_called()

    def test_symlinked_output_directory_is_rejected_before_preparation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            build = root/'build'
            build.mkdir()
            (root/'outside').mkdir()
            (build/'raster-engine-source').symlink_to(root/'outside', target_is_directory=True)
            with mock.patch.object(fpgatool, 'BUILD_ROOT', build), mock.patch.object(fpgatool, 'run') as run:
                with self.assertRaisesRegex(fpgatool.FPGAToolError, 'unsafe or preexisting'):
                    targets.build_legacy_target(fpgatool, argparse.Namespace(target='raster-engine', board='basys3'))
                run.assert_not_called()

    def test_target_owns_seed_buffering_and_unique_attempts(self):
        with tempfile.TemporaryDirectory() as temp:
            build_root = Path(temp).resolve()
            entries = []
            def prepare(command, *, log_path):
                self.assertTrue(command[1].endswith('/scripts/prepare_raster_engine.py'))
                name = command[-2]
                self.assertEqual(command[-1], '--reserved-attempt')
                self.assertTrue(name.isidentifier())
                entry = build_root/'raster-engine-source'/name/'raster_rounded.py'
                entry.parent.mkdir(parents=True)
                entry.write_text('# staged entry')
                self.assertTrue((build_root/'basys3'/name/'build-manifest.json').is_file())
                log_path.write_text('prepared')
                entries.append(entry)
            def implement(tool, build, recipe, attempt, *, entry):
                required_clocks = dict(recipe.acceptance.clocks)
                seed = recipe.implementation.seed
                bitstream = recipe.implementation.bitstream
                buffer_bram_inputs = 'buffer-bram-inputs' in recipe.implementation.transforms
                self.assertEqual(recipe.backend, 'fpgatool-openxc7')
                self.assertEqual(required_clocks, {'clk_148p5': 148.5, 'clk_74p25': 74.25, 'jtag_drck': 12.0, 'jtag_update': 12.0})
                self.assertEqual(seed, 4)
                self.assertTrue(buffer_bram_inputs)
                self.assertEqual(entry, entries[-1])
                self.assertEqual(bitstream, 'raster-rounded-1080p60-basys3')
                (build/(bitstream+'.bit')).write_bytes(b'fake bitstream')
            # Relative output presentation uses ROOT; keep the temporary tree
            # beneath an artificial tool root for this orchestration-only test.
            with mock.patch.object(fpgatool, 'BUILD_ROOT', build_root/'build'), mock.patch.object(targets, 'source_identity', return_value={'dirty': False, 'commit': 'test'}):
                # Keep the fake preparation rooted at the configured BUILD_ROOT.
                build_root = fpgatool.BUILD_ROOT
                with mock.patch.object(fpgatool, 'run', side_effect=prepare) as run, mock.patch.object(implementation, 'run_generic_named', side_effect=implement) as impl:
                    args = argparse.Namespace(target='raster-engine', board='basys3')
                    first = targets.build_legacy_target(fpgatool, args)
                    second = targets.build_legacy_target(fpgatool, args)
                    self.assertNotEqual(first, second)
                    self.assertTrue(first.is_file() and second.is_file())
                    self.assertEqual(run.call_count, 2)
                    self.assertEqual(impl.call_count, 2)
                    for bit in (first, second):
                        data = json.loads((bit.parent/'build-manifest.json').read_text())
                        self.assertEqual(data['status'], 'succeeded')
                        self.assertEqual(data['options']['seed'], 4)
                        self.assertEqual(data['bitstream']['bytes'], len(b'fake bitstream'))
                        self.assertEqual(data['qualification']['physical'], 'not-run')


if __name__ == '__main__':
    unittest.main()
