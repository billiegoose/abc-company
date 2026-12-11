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
        cls.recipe = cls.registry.resolve('examples/blink')
        cls.raw = nx.discover(recipes.WORKSPACE)[1][cls.recipe.id]

    @unittest.skipUnless(shutil.which('nix'), 'requires local NAR hashing')
    def test_corrected_timing_database_replay_rejects_missing_modified_and_invalid_evidence(self):
        import copy
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)/'nix'
            db = root/nx.TIMING_DB
            db.mkdir(parents=True)
            binary = db/nx.DB_BINARY
            audit = db/nx.DB_AUDIT
            binary.write_bytes(b'corrected database')
            valid = {'original': {'variants': 4, 'arcs': 936, 'invalid_arcs': 1,
                                  'invalid_pins': [['clock', 'invalid']]},
                     'corrected': {'variants': 4, 'arcs': 1512, 'invalid_arcs': 0,
                                   'invalid_pins': []}}
            audit.write_text(json.dumps(valid))
            row = {'drv': '/nix/store/db.drv', 'output': '/nix/store/db'}
            graph = {nx.TIMING_DB: row, 'route': {'drv': '/nix/store/route.drv',
                                                  'output': '/nix/store/route'}}
            route = {'options': {'timingModel': 'rfv2-corrected'},
                     'tools': {'chipdb': row['output'], 'chipdbName': nx.DB_ALIAS}}
            def fingerprint():
                with tempfile.TemporaryDirectory() as t:
                    d = Path(t)
                    shutil.copyfile(binary, d/nx.DB_BINARY)
                    shutil.copyfile(audit, d/nx.DB_AUDIT)
                    (d/nx.DB_ALIAS).symlink_to(nx.DB_BINARY)
                    return nx.nar_hash(d)
            closure = {row['drv']: {'narHash': 'drv-hash', 'narSize': 1},
                       row['output']: {'deriver': row['drv'], 'narHash': fingerprint(), 'narSize': 1},
                       graph['route']['drv']: {'references': [row['drv']]}}
            def replay():
                return nx.verify_timing_database(root, graph, closure, route)
            evidence = replay()
            self.assertEqual(evidence['output'], row['output'])
            self.assertEqual(evidence['narHash'], closure[row['output']]['narHash'])
            self.assertEqual([r['path'] for r in evidence['files']],
                             ['nix/timing-database/'+nx.DB_BINARY, 'nix/timing-database/'+nx.DB_AUDIT])
            original = audit.read_bytes()
            original_nar = closure[row['output']]['narHash']
            for missing in (binary, audit):
                content = missing.read_bytes()
                missing.unlink()
                with self.assertRaisesRegex(recipes.RecipeError, 'incomplete corrected timing database'):
                    replay()
                missing.write_bytes(content)
            audit.write_bytes(original+b'\n')
            with self.assertRaisesRegex(recipes.RecipeError, 'NAR identity differs'):
                replay()
            audit.write_bytes(original)
            binary.write_bytes(b'substituted binary')
            with self.assertRaisesRegex(recipes.RecipeError, 'NAR identity differs'):
                replay()
            binary.write_bytes(b'corrected database')
            for changes in ({'arcs': 0}, {'invalid_arcs': 1, 'invalid_pins': [['bad', 'pin']]},
                            {'invalid_arcs': False}, {'variants': 0}, {'invalid_pins': [['bad', 'pin']]}):
                with self.subTest(changes=changes):
                    invalid = copy.deepcopy(valid)
                    invalid['corrected'].update(changes)
                    audit.write_text(json.dumps(invalid))
                    closure[row['output']]['narHash'] = fingerprint()
                    with self.assertRaisesRegex(recipes.RecipeError, 'invalid corrected timing audit'):
                        replay()
            audit.write_bytes(original)
            closure[row['output']]['narHash'] = original_nar
            route['tools']['chipdb'] = '/nix/store/substitute'
            with self.assertRaisesRegex(recipes.RecipeError, 'route dependency differs'):
                replay()
            route['tools']['chipdb'] = row['output']
            closure[graph['route']['drv']]['references'] = []
            with self.assertRaisesRegex(recipes.RecipeError, 'route dependency differs'):
                replay()
            closure[graph['route']['drv']]['references'] = [row['drv']]
            (db/nx.DB_ALIAS).symlink_to(nx.DB_BINARY)
            with self.assertRaisesRegex(recipes.RecipeError, 'incomplete corrected timing database'):
                replay()
            (db/nx.DB_ALIAS).unlink()
            self.assertEqual(replay(), evidence)

    def test_live_registry_is_independent_of_historical_data(self):
        import copy
        registry, projection = nx.discover(recipes.WORKSPACE)
        self.assertEqual(registry, self.registry)
        raw = copy.deepcopy(projection[self.recipe.id])
        raw['physical']['tests'][0]['expected'] += ' Reviewed change.'
        updated = nx.validate_projection(recipes.WORKSPACE, {self.recipe.id: raw}).resolve(self.recipe.id)
        self.assertNotEqual(recipes.recipe_digest(updated), recipes.recipe_digest(self.recipe))
        self.assertNotEqual(updated.physical_tests, self.recipe.physical_tests)
        self.assertEqual(recipes.recipe_digest(self.recipe), nx.digest(projection[self.recipe.id]))
        for key in ('fpgatool/unknown', 'fpgatool/kitchen-sink-demo', '../blink', 'invalid'):
            bad = copy.deepcopy(projection[self.recipe.id])
            bad['id'] = key
            with self.subTest(key=key), self.assertRaises(recipes.RecipeError):
                nx.validate_projection(recipes.WORKSPACE, {key: bad})

    def test_legacy_default_and_explicit_dispatch(self):
        self.assertEqual(tool.parser().parse_args(['targets']).engine, 'legacy')
        with patch.object(nx, 'discover', return_value=(self.registry, {})) as discover:
            args = tool.parser().parse_args(['build', '--target', self.recipe.id, '--engine', 'nix'])
            with patch.object(nx, 'build', return_value=Path('mock.bit')) as build:
                self.assertEqual(targets.build_target(tool, args), Path('mock.bit'))
                build.assert_called_once_with(tool, args)
            discover.assert_called_once()

    def test_kitchen_sink_compatibility_dispatch(self):
        for name in ('fpgatool/kitchen-sink-demo', 'kitchen-sink-demo', 'kitchen-sink-composed', 'kitchen-sink', nx.MACHINE_TARGET):
            for engine in ('legacy', 'nix'):
                with self.subTest(name=name, engine=engine), patch.object(nx, 'build', return_value='composed.bit') as build:
                    args = argparse.Namespace(target=name, board='basys3', engine=engine)
                    self.assertEqual(targets.build_target(tool, args), 'composed.bit')
                    build.assert_called_once_with(tool, args)
                    self.assertEqual(self.registry.resolve(name).id, nx.MACHINE_TARGET)

    def test_migrated_standard_targets_never_dispatch_to_legacy(self):
        for target in sorted(nx.STANDARD_TARGETS - {'examples/blink'} - nx.PARITY_OPENXC7):
            recipe = self.registry.resolve(target)
            for name in (target, *recipe.aliases):
                for engine in ('legacy', 'nix'):
                    with self.subTest(name=name, engine=engine), patch('targets.discover_recipes', return_value=self.registry), patch.object(nx, 'build', return_value=Path('flash.bit')) as build:
                        args = argparse.Namespace(target=name, board='basys3', engine=engine)
                        self.assertEqual(targets.build_target(tool, args), Path('flash.bit'))
                        build.assert_called_once_with(tool, args)
            for backend in (None, 'openxc7', 'vivado'):
                with self.subTest(source=recipe.entry, backend=backend), patch('recipes.discover_recipes', return_value=self.registry), patch('targets.discover_recipes', return_value=self.registry), patch('generate_inputs.prepare_build_inputs'), patch.object(nx, 'build', return_value=Path('flash.bit')) as build:
                    args = argparse.Namespace(source=str(recipe.entry), target=None, board='basys3', engine='legacy', backend=backend, comb=False)
                    self.assertEqual(tool._cmd_build(args), Path('flash.bit'))
                    self.assertEqual(build.call_args.args[1].target, target)
                    self.assertEqual(build.call_args.args[1].backend, backend)
            with patch.object(nx, 'discover', return_value=(self.registry, {})), patch.object(nx, 'reserve_attempt', side_effect=RuntimeError('canonical graph selected')) as reserve:
                args = argparse.Namespace(target=target, board='basys3', engine='legacy', backend='openxc7')
                with self.assertRaisesRegex(RuntimeError, 'canonical graph selected'):
                    nx.build(tool, args)
                reserve.assert_called_once()
                reserve.reset_mock()
                args.backend = 'vivado'
                with self.assertRaises(recipes.RecipeError):
                    nx.build(tool, args)
                reserve.assert_not_called()

    def test_standard_pin_acceptance_rejects_wrong_inventory_and_bindings(self):
        from toolchain.openxc7 import acceptance as a
        import copy
        xdc = (tool.ROOT/'boards/basys3/pins.xdc').read_text()
        import re
        locations = {port:pin for pin,port in re.findall(r'^set_property LOC (\w+) \[get_ports (\w+)\]$', xdc, re.M)}
        for target, directions in a.STANDARD_PORTS.items():
            ports = {name: {'direction': direction, 'bits': [i+2]} for i,(name,direction) in enumerate(directions.items())}
            cells = {name: {'type':'PAD','attributes': {'LOC':locations[name], 'IOSTANDARD':'LVCMOS33','NEXTPNR_BEL':f'IOB_X0Y{i}/IOB33M.PAD'}, 'connections':{'PAD':port['bits']}} for i,(name,port) in enumerate(ports.items())}
            package = 'site,pin\n' + ''.join(f'IOB_X0Y{i},{locations[name]}\n' for i,name in enumerate(ports))
            mapped = {'ports':ports}
            routed = {'ports':ports,'cells':cells}
            self.assertEqual(a.check_standard_pads(target,mapped,routed,xdc,package), {name:locations[name] for name in ports})
            name = next(iter(ports))
            for field, value in [('LOC','WRONG'),('IOSTANDARD','LVCMOS18'),('NEXTPNR_BEL','IOB_X999Y0/IOB33M.PAD')]:
                bad = copy.deepcopy(routed)
                bad['cells'][name]['attributes'][field] = value
                with self.assertRaises(a.TimingError):
                    a.check_standard_pads(target,mapped,bad,xdc,package)
            bad = copy.deepcopy(routed)
            del bad['cells'][name]
            with self.assertRaises(a.TimingError):
                a.check_standard_pads(target,mapped,bad,xdc,package)

    def test_compatibility_explicit_backend_is_not_a_monolithic_fallback(self):
        recipe = self.registry.resolve(nx.MACHINE_TARGET)
        with patch.object(nx, 'discover', return_value=(self.registry, {})), patch.object(nx, 'reserve_attempt', side_effect=RuntimeError('canonical graph selected')) as reserve:
            args = tool.parser().parse_args(['build', '--target', 'fpgatool/kitchen-sink-demo', '--backend', 'openxc7'])
            with self.assertRaisesRegex(RuntimeError, 'canonical graph selected'):
                nx.build(tool, args)
            reserve.assert_called_once()
            self.assertEqual(reserve.call_args.args[-1], recipe.id)
            reserve.reset_mock()
            args.backend = 'vivado'
            with self.assertRaises(recipes.RecipeError):
                nx.build(tool, args)
            reserve.assert_not_called()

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

    def test_parity_named_and_source_dispatch_select_private_or_open_graph(self):
        for target in sorted(nx.PARITY_OPENXC7):
            recipe = self.registry.resolve(target)
            for backend in (None, 'openxc7', 'vivado'):
                selected = target + ('-vivado' if backend == 'vivado' else '')
                with self.subTest(target=target, backend=backend), patch('targets.discover_recipes', return_value=self.registry), patch('recipes.discover_recipes', return_value=self.registry), patch('generate_inputs.prepare_build_inputs'), patch.object(nx, 'build', return_value=Path('parity.bit')) as build:
                    args = argparse.Namespace(target=target, board='basys3', engine='legacy', backend=backend, comb=False)
                    self.assertEqual(targets.build_target(tool, args), Path('parity.bit'))
                    self.assertEqual(build.call_args.args[1].target, selected)
                    self.assertEqual(build.call_args.args[1].engine, 'nix')
                    self.assertIsNone(build.call_args.args[1].backend)
                    build.reset_mock()
                    args.target = None
                    args.source = str(recipe.entry)
                    self.assertEqual(tool._cmd_build(args), Path('parity.bit'))
                    self.assertEqual(build.call_args.args[1].target, selected)
                    self.assertEqual(build.call_args.args[1].engine, 'nix')
            with patch('targets.discover_recipes', return_value=self.registry), patch.object(nx, 'build') as build:
                with self.assertRaises(tool.FPGAToolError):
                    targets.build_target(tool, argparse.Namespace(target=target+'-vivado', board='basys3', engine='legacy', backend='openxc7'))
                build.assert_not_called()

    def test_unsupported_graph_never_falls_back(self):
        with patch.object(nx, 'discover', return_value=(self.registry, {})), patch.object(nx, 'reserve_attempt') as reserve:
            with self.assertRaisesRegex(recipes.RecipeError, 'currently available only'):
                nx.build(tool, argparse.Namespace(target='tests/uart-text-capture', board='basys3'))
            reserve.assert_not_called()

    def test_denied_or_failed_attempt_is_terminal_and_unique(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(tool, 'BUILD_ROOT', Path(temp).resolve()), \
                patch.object(nx, 'discover', return_value=(self.registry, {self.recipe.id: self.raw})), \
                patch.object(nx, 'source_identity', return_value={'dirty': False, 'commit': 'fixture'}), \
                patch('nix_execution.active_admission', side_effect=ValueError('capacity unavailable')), \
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
                # Python initializes site-packages before the application can
                # disable bytecode writes. An in-tree virtualenv is installed
                # interpreter infrastructure, not application source.
                env_cache = cache.joinpath(*Path(sys.prefix).resolve().parts[1:])
                cached = [p for p in app_cache.rglob('*.pyc')
                          if not (sys.prefix != sys.base_prefix and p.is_relative_to(env_cache))]
                self.assertEqual(cached, [])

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
