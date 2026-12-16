"""Compatibility selections cannot change engines or silently drop options."""
from argparse import Namespace
from pathlib import Path
import json
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import fpgatool as tool
import recipes
from nix_targets import discover
import source_build as src
from development_build import request
from nix_boards import evaluate

ROOT = tool.ROOT.parent.parent
FIXTURES = ROOT/'platform/fpgatool/experiments/nix-development'


class SourceBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = discover(recipes.WORKSPACE)[0]

    def args(self, **values):
        return Namespace(board='basys3', backend=None, comb=False, **values)

    def test_every_registered_board_entry_selects_canonical_inputs(self):
        for recipe in self.registry.recipes:
            if recipe.kind != 'board' or recipe.entry is None:
                continue
            args = self.args()
            args.backend = recipe.backend.removeprefix('fpgatool-')
            with self.subTest(recipe=recipe.id):
                self.assertEqual(src.resolve_source(self.registry, recipe.entry, args), recipe)
                args.target = recipe.id
                self.assertEqual(src.named_recipe(self.registry, args), recipe)
                args.board = 'wrong-board'
                with self.assertRaises(recipes.RecipeError):
                    src.resolve_source(self.registry, recipe.entry, args)

    def test_backend_counterparts_and_unsupported_selections(self):
        for target in ('examples/blink', 'tests/regression-suite/pypeline-parity-auto',
                       'tests/regression-suite/pypeline-parity-registers'):
            args = self.args(target=target)
            args.backend = 'vivado'
            self.assertEqual(src.named_recipe(self.registry, args).id, target+'-vivado')
        args = self.args(target='examples/vga-480p-bars')
        args.backend = 'vivado'
        with self.assertRaisesRegex(recipes.RecipeError, 'unsupported backend'):
            src.named_recipe(self.registry, args)
        with self.assertRaises(recipes.RecipeError):
            src.resolve_source(self.registry, self.registry.resolve(args.target).entry, args)

    def test_synthesis_mode_must_agree(self):
        for target, accepted in (('examples/blink', False),
                                 ('tests/regression-suite/pypeline-parity-auto', False),
                                 ('tests/regression-suite/pypeline-parity-registers', True),
                                 ('examples/flash-spi-read', True)):
            args = self.args()
            args.comb = True
            recipe = self.registry.resolve(target)
            if accepted:
                self.assertEqual(src.resolve_source(self.registry, recipe.entry, args), recipe)
            else:
                with self.assertRaisesRegex(recipes.RecipeError, '--comb conflicts'):
                    src.resolve_source(self.registry, recipe.entry, args)

    def test_direct_registered_dispatch_uses_canonical_nix(self):
        recipe = self.registry.resolve('examples/blink')
        args = self.args(source=str(recipe.entry), target=None)
        with patch('nix_targets.discover', return_value=(self.registry, {})), \
             patch('generate_inputs.prepare_build_inputs'), patch('nix_targets.build', return_value=Path('nix.bit')) as build:
            self.assertEqual(tool._cmd_build(args), Path('nix.bit'))
        selected = build.call_args.args[1]
        self.assertEqual((selected.target, selected.backend), (recipe.id, None))

    def test_monolithic_source_and_unregistered_implicit_build_fail(self):
        for source, message in ((ROOT/src.RETIRED, 'design source does not exist'),
                                (FIXTURES/'automatic.py', 'requires --recipe')):
            with patch('generate_inputs.prepare_build_inputs'), patch('nix_targets.discover', return_value=(self.registry, {})), \
                 patch('development_build.build') as build:
                with self.assertRaisesRegex((recipes.RecipeError, tool.FPGAToolError), message):
                    tool._cmd_build(self.args(source=str(source), target=None))
                build.assert_not_called()
        for alias in ('kitchen-sink', 'kitchen-sink-demo', 'fpgatool/kitchen-sink-demo'):
            self.assertEqual(self.registry.resolve(alias).id, 'fpgatool/kitchen-sink-composed')

    def test_explicit_development_recipe_and_conflicts(self):
        for mode in ('automatic', 'registers'):
            args = self.args()
            raw, apply = request(ROOT, str(FIXTURES/(mode+'.nix')), FIXTURES/(mode+'.py'), args)
            self.assertIn('@SOURCE@', apply)
            self.assertIn('assert g.recipe ==', apply)
            self.assertEqual(raw['implementation']['route']['seed'], 2)
            self.assertEqual(raw['physical']['tests'], [])
            for attr, value, message in (('board', 'wrong', 'board or backend'),
                                         ('backend', 'vivado', 'board or backend')):
                setattr(args, attr, value)
                with self.assertRaisesRegex(recipes.RecipeError, message):
                    request(ROOT, str(FIXTURES/(mode+'.nix')), FIXTURES/(mode+'.py'), args)
                setattr(args, attr, 'basys3' if attr == 'board' else None)
            with self.assertRaisesRegex(recipes.RecipeError, 'source conflicts'):
                request(ROOT, str(FIXTURES/(mode+'.nix')), FIXTURES/'other.py', args)
            args.comb = True
            if mode == 'automatic':
                with self.assertRaisesRegex(recipes.RecipeError, '--comb conflicts'):
                    request(ROOT, str(FIXTURES/(mode+'.nix')), FIXTURES/(mode+'.py'), args)

    def test_development_uses_typed_evaluator(self):
        expr = '(import (root + "/nix/lib") { inherit lib; }).evalDevelopment [ { board="basys3"; backend="fpgatool-openxc7"; design={ entry="a.py"; inputs=["a.py"]; }; implementation={ synthesis="invalid"; bitstream="test"; }; acceptance.clocks.board=100; } ]'
        with self.assertRaises(ValueError):
            evaluate(ROOT, expr)

    def test_source_normalization_allows_repository_development_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            toolroot = root/'platform/fpgatool'
            toolroot.mkdir(parents=True)
            source = root/'projects/probe.py'
            source.parent.mkdir()
            source.touch()
            with patch.object(tool, 'ROOT', toolroot):
                self.assertEqual(tool.normalize_source(source, workspace=True), source)
                with self.assertRaises(tool.FPGAToolError):
                    tool.normalize_source(source)

    def test_seed_only_invalidates_routing_and_downstream_stages(self):
        module = json.dumps(str(FIXTURES/'registers.nix'))
        expression = ('f: let m = builtins.toPath ' + module + '; '
            + 'a = f { modules = [ m ]; }; '
            + 'b = f { modules = [ m ({lib,...}: {implementation.route.seed = lib.mkForce 3; implementation.route.timing_ripup = true; implementation.route.timing_weight = 20;}) ]; }; '
            + 'in { elaborate = a.elaborate.drvPath == b.elaborate.drvPath; '
            + 'map = a.map.drvPath == b.map.drvPath; route = a.route.drvPath != b.route.drvPath; '
            + 'accept = a.accept.drvPath != b.accept.drvPath; pack = a.pack.drvPath != b.pack.drvPath; }')
        result = subprocess.check_output(['nix', '--extra-experimental-features', 'nix-command flakes',
            '--offline', '--option', 'eval-cache', 'false', 'eval', '--impure', '--json',
            '.#fpgaDevelopment.x86_64-linux', '--apply', expression], cwd=ROOT, text=True)
        self.assertEqual(json.loads(result), dict(elaborate=True, map=True, route=True, accept=True, pack=True))

    def test_run_builds_before_volatile_load(self):
        args = self.args(source=str(FIXTURES/'registers.py'))
        events = []
        with patch.object(tool, 'cmd_build', side_effect=lambda a: events.append('build') or Path('nix.bit')), \
             patch.object(tool, 'load_bitstream', side_effect=lambda *a: events.append('load')) as load:
            tool.cmd_run(args)
        self.assertEqual(events, ['build', 'load'])
        load.assert_called_once_with('basys3', Path('nix.bit'))
        with patch.object(tool, 'cmd_build', side_effect=recipes.RecipeError('failed')), patch.object(tool, 'load_bitstream') as load:
            with self.assertRaises(recipes.RecipeError):
                tool.cmd_run(args)
            load.assert_not_called()
