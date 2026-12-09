"""Host-only CLI migration and failure-manifest tests; no build or board access."""
import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fpgatool as tool
import nix_targets as nx
import recipes
import targets


class NixTargets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = recipes.discover_recipes()
        cls.recipe = cls.registry.resolve('fpgatool/blink')
        import tomllib
        cls.raw = tomllib.loads(cls.recipe.path.read_text())

    def test_legacy_default_and_explicit_dispatch(self):
        self.assertEqual(tool.parser().parse_args(['targets']).engine, 'legacy')
        with patch.object(nx, 'discover', return_value=(self.registry, {})) as discover:
            args = tool.parser().parse_args(['build', '--target', self.recipe.id, '--engine', 'nix'])
            with patch.object(nx, 'build', return_value=Path('mock.bit')) as build:
                self.assertEqual(targets.build_target(tool, args), Path('mock.bit'))
                build.assert_called_once_with(tool, args)
            discover.assert_called_once()

    def test_composed_default_dispatch_and_reviewed_physical_profile(self):
        import qualification_physical as physical
        recipe = self.registry.resolve(nx.MACHINE_TARGET)
        args = tool.parser().parse_args(['build', '--target', recipe.id])
        with patch.object(nx, 'build', return_value=Path('composed.bit')) as build:
            self.assertEqual(targets.build_target(tool, args), Path('composed.bit'))
            build.assert_called_once_with(tool, args)
        physical.validate_plan(tool, recipe, recipe.physical_tests, 'ABC', '/dev/cu.usbserial-ABC')
        with self.assertRaisesRegex(physical.QualificationError, 'requires explicit FTDI'):
            physical.validate_plan(tool, recipe, recipe.physical_tests, 'ABC', None)
        from dataclasses import replace
        for forged in (replace(recipe, machine='kitchen-sink-black'), replace(recipe, backend='fpgatool-vivado')):
            with self.assertRaisesRegex(physical.QualificationError, 'profile differs'):
                physical.validate_plan(tool, forged, forged.physical_tests, 'ABC', None)
        with self.assertRaisesRegex(physical.QualificationError, 'unexpected flash'):
            physical.validate_plan(tool, recipe, recipe.physical_tests, 'ABC', None, flash_register_authorization=physical.QUAD_ENABLE_SCOPE)

    def test_composed_behavior_requires_bound_successful_build(self):
        recipe = self.registry.resolve(nx.MACHINE_TARGET)
        for data in (None, {}, {'status':'failed'}):
            with self.assertRaisesRegex(recipes.RecipeError, 'verified Nix build'):
                nx.composed_behavior(tool, recipe, data)

    def test_bundle_replay_does_not_write_source_tree(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp)
            source = workspace/'nix/packages/implementation-bundle.py'
            source.parent.mkdir(parents=True)
            shutil.copyfile(recipes.WORKSPACE/'nix/packages/implementation-bundle.py', source)
            with patch.object(sys, 'dont_write_bytecode', False):
                bundle = nx.bundle_module(workspace)
            self.assertTrue(callable(bundle.verify))
            self.assertEqual(list(source.parent.iterdir()), [source])

    def test_unsupported_graph_never_falls_back(self):
        with patch.object(nx, 'discover', return_value=(self.registry, {})), patch.object(nx, 'reserve_attempt') as reserve:
            with self.assertRaisesRegex(recipes.RecipeError, 'currently available only'):
                nx.build(tool, argparse.Namespace(target='raster-engine', board='basys3'))
            reserve.assert_not_called()

    def test_denied_or_failed_attempt_is_terminal_and_unique(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(tool, 'BUILD_ROOT', Path(temp).resolve()), \
                patch.object(nx, 'discover', return_value=(self.registry, {self.recipe.id: self.raw})), \
                patch.object(nx, 'source_identity', return_value={'dirty': False, 'commit': 'fixture'}), \
                patch('nix_execution.Admission', side_effect=ValueError('capacity unavailable')), \
                patch('nix_execution.run_build') as realize:
            args = argparse.Namespace(target=self.recipe.id, board='basys3', engine='nix')
            for _ in range(2):
                with self.assertRaisesRegex(tool.FPGAToolError, 'capacity unavailable'):
                    nx.build(tool, args)
            manifests = list(Path(temp).rglob('build-manifest.json'))
            self.assertEqual(len(manifests), 2)
            for path in manifests:
                data = json.loads(path.read_text())
                self.assertEqual(data['status'], 'failed')
                self.assertEqual(data['engine'], 'nix')
                self.assertEqual(data['stages'][-1]['status'], 'failed')
                self.assertNotIn('bitstream', data)
            realize.assert_not_called()

    @unittest.skipUnless(shutil.which('nix') and shutil.which('nix-store'), 'requires local pinned Nix evaluation')
    def test_actual_cli_discovery_does_not_persist_application_bytecode(self):
        workspace = recipes.WORKSPACE
        with tempfile.TemporaryDirectory() as temp:
            cache = Path(temp)/'cache'
            env = dict(os.environ, PYTHONPYCACHEPREFIX=str(cache))
            env.pop('PYTHONDONTWRITEBYTECODE', None)
            for args in (['targets', '--engine', 'nix'], ['describe', 'raster-engine', '--engine', 'nix']):
                result = subprocess.run([sys.executable, str(tool.ROOT/'fpgatool.py'), *args],
                                        cwd=workspace, env=env, capture_output=True, text=True, check=True)
                self.assertIn('raster-engine', result.stdout)
                app_cache = cache.joinpath(*tool.ROOT.parts[1:])
                self.assertFalse(app_cache.exists(), list(app_cache.rglob('*')))

    @unittest.skipUnless(shutil.which('nix') and shutil.which('nix-store'), 'requires local pinned Nix evaluation')
    def test_live_readonly_registry_and_aliases(self):
        actual, raw = nx.discover(recipes.WORKSPACE)
        self.assertEqual(actual, self.registry)
        self.assertEqual(set(raw), {r.id for r in actual.recipes})
        self.assertEqual(actual.resolve('raster-engine'), actual.resolve('raster-engine/runtime'))
        for engine in ('legacy', 'nix'):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                targets.describe_target(tool, 'raster-engine', engine=engine)
            if engine == 'legacy':
                baseline = output.getvalue()
            else:
                self.assertEqual(output.getvalue(), baseline)


if __name__ == '__main__':
    unittest.main()
