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
from nix_targets import discover
import implementation
import fpgatool


class RasterBuildTargetTests(unittest.TestCase):
    def test_actual_stage_includes_font_metrics_catalog(self):
        project = ROOT.parent.parent / 'projects/raster-engine'
        script = """from pathlib import Path
import tempfile
from unittest.mock import patch
from compiler import tool
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root/'fpgatool.py').touch()
    (root/'examples').mkdir()
    with patch.object(tool, 'resolve_tool_root', return_value=root):
        _, staged = tool.stage('metrics_test')
    assert (staged/'scene-font-metrics.json').read_bytes() == (Path.cwd()/'scene-font-metrics.json').read_bytes()
"""
        subprocess.run([sys.executable, '-c', script], cwd=project, check=True)
        recipe = discover(targets.WORKSPACE)[0].resolve('raster-engine')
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
        registry = discover(targets.WORKSPACE)[0]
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





if __name__ == '__main__':
    unittest.main()
