"""Host-only tests for recipe discovery, validation and trust boundaries."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import recipes
import nix_targets
import nix_boards
import tomllib


BOARD = '''schema = 1
id = "fpgatool/example"
kind = "board"
board = "basys3"
backend = "fpgatool-openxc7"
[design]
entry = "tools/fpgatool/examples/example.py"
inputs = ["tools/fpgatool/examples"]
[implementation]
synthesis = "auto-pipelined"
bitstream = "example"
[acceptance]
max_hold_violations = 0
require_device_id = true
[acceptance.clocks]
board = 100.0
[qualification]
checks = ["native-test"]
references = ["docs/evidence.md"]
[[physical.tests]]
id = "observe"
kind = "vga"
instructions = "Inspect the physical monitor."
expected = "Correct pixels."
destructive = false
'''

SIM = '''schema = 1
id = "fpgatool/capture"
kind = "simulation"
board = "basys3"
backend = "fpgatool-hdl"
[design]
entry = "tools/fpgatool/examples/example.py"
inputs = ["tools/fpgatool/examples"]
[qualification]
checks = ["exact-frame"]
fixtures = ["docs/evidence.md"]
'''


class RecipeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.board_projection = nix_boards.discover(ROOT.parent.parent)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.workspace = Path(temp.name).resolve()
        self.boards = dict(self.board_projection)
        self.write('tools/fpgatool/examples/example.py', 'raise RuntimeError("must never import during discovery")\n')
        self.write('docs/evidence.md', '# Historical evidence only\n')
        self.target = 'nix/targets/fpgatool/example.nix'
        self.projection = {}
        self.write(self.target, BOARD)

    def write(self, relative, content):
        path = self.workspace / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_relative_to(self.workspace/'nix/targets') and path.suffix == '.nix':
            key = path.relative_to(self.workspace/'nix/targets').with_suffix('').as_posix()
            # The compact fixture syntax is test-only. Production accepts the
            # evaluated dictionary, never reads a TOML target definition.
            self.projection[key] = content
            path.write_text('# synthetic Nix registration\n')
        else:
            path.write_text(content)
        return path

    def discover(self):
        try:
            raw = {key: tomllib.loads(value) for key, value in self.projection.items()}
        except ValueError as exc:
            raise recipes.RecipeError(f'target.nix fixture: {exc}') from exc
        return nix_targets.validate_projection(self.workspace, raw, self.boards)

    def rejected(self, content, match):
        self.write(self.target, content)
        with self.assertRaisesRegex(recipes.RecipeError, match):
            self.discover()

    def test_projection_validation_for_both_roots(self):
        self.write('nix/targets/fpgatool/capture.nix', SIM)
        self.write('nix/targets/new-project/other.nix', BOARD.replace('id = "fpgatool/example"', 'id = "new-project/other"'))
        self.write('tools/fpgatool/targets/unregistered/README.md', 'not a target')
        with mock.patch('subprocess.run') as execute:
            registry = self.discover()
            execute.assert_not_called()
        self.assertEqual(registry.names, ('fpgatool/capture', 'fpgatool/example', 'new-project/other'))
        self.assertEqual(registry.resolve('new-project/other').owner, 'new-project')
        capture = registry.resolve('fpgatool/capture')
        self.assertEqual(capture.kind, 'simulation')
        self.assertIsNone(capture.implementation)
        self.assertEqual(capture.physical_tests, ())

    def test_nested_target_namespace_and_alias(self):
        target = 'tests/regression-suite/example'
        alias = 'tests/regression-suite/legacy'
        path = self.write(f'nix/targets/{target}.nix', BOARD.replace('id = "fpgatool/example"', f'id = "{target}"').replace(
            'kind = "board"', f'aliases = ["{alias}"]\nkind = "board"'))
        registry = self.discover()
        recipe = registry.resolve(target)
        self.assertEqual(recipe.owner, 'tests/regression-suite')
        self.assertEqual(recipe.path, path)
        self.assertEqual(registry.resolve(alias), recipe)
        self.assertNotEqual(registry.resolve('fpgatool/example'), recipe)

    def test_nested_target_rejects_malformed_components_and_wrong_identity(self):
        for target in ('tests//example', 'tests/../example', '/tests/example',
                       'tests/example/', 'tests/Regression/example', 'tests/regression--suite/example'):
            with self.subTest(target=target), self.assertRaises(recipes.RecipeError):
                nix_targets.validate_projection(self.workspace, {target: tomllib.loads(BOARD)}, self.boards)
        target = 'tests/regression-suite/example'
        self.write(f'nix/targets/{target}.nix', BOARD)
        with self.assertRaisesRegex(recipes.RecipeError, 'id must match'):
            self.discover()

    def test_versions_and_unknown_fields_at_every_level(self):
        for old, new in [('schema = 1', 'schema = 2'), ('schema = 1', 'schema = true'),
                         ('schema = 1', 'schema = 1\nextra = 2'),
                         ('schema = 1', 'schema = 1\nclass = \"candidate\"'),
                         ('[design]', '[design]\ncommand = "anything"'),
                         ('[implementation]', '[implementation]\nextra = 1'),
                         ('[acceptance]', '[acceptance]\nallow_failure = true'),
                         ('[qualification]', '[qualification]\nextra = 1'),
                         ('[[physical.tests]]', '[[physical.tests]]\nevidence = "simulation"')]:
            with self.subTest(new=new):
                self.rejected(BOARD.replace(old, new), 'unknown fields|expected integer')
        self.rejected(BOARD.replace('schema = 1', 'schema = 1\nschema = 1'), 'overwrite|duplicate|Cannot')

    def test_stable_id_and_duplicate_id_or_alias(self):
        self.rejected(BOARD.replace('fpgatool/example', 'fpgatool/renamed'), 'id must match')
        self.rejected(BOARD.replace('fpgatool/example', '../example'), 'id must match')
        self.write(self.target, BOARD.replace('kind = "board"', 'aliases = ["legacy"]\nkind = "board"'))
        self.assertEqual(self.discover().resolve('legacy').id, 'fpgatool/example')
        self.write('nix/targets/fpgatool/capture.nix', SIM.replace('kind = "simulation"', 'aliases = ["legacy"]\nkind = "simulation"'))
        with self.assertRaisesRegex(recipes.RecipeError, 'duplicate target ID or alias'):
            self.discover()

    def test_reject_missing_registration_and_symlinks(self):
        path = self.workspace/self.target
        original = path.with_name('other.nix')
        path.rename(original)
        with self.assertRaisesRegex(recipes.RecipeError, 'missing regular Nix registration'):
            self.discover()
        path.symlink_to(original)
        with self.assertRaisesRegex(recipes.RecipeError, 'missing regular Nix registration'):
            self.discover()
        path.unlink()
        original.rename(path)
        self.write('tools/fpgatool/targets/example/historical-reference', 'historical-only\n')
        with self.assertRaisesRegex(recipes.RecipeError, 'historical target'):
            self.discover()

    def test_paths_are_existing_portable_and_confined(self):
        original = 'tools/fpgatool/examples/example.py'
        for value in ('/tmp/example.py', '../example.py', 'tools/../example.py',
                      'tools//example.py', 'tools/./example.py', 'missing.py',
                      'tools/fpgatool/examples', 'C:/example.py'):
            with self.subTest(value=value):
                self.rejected(BOARD.replace(original, value), 'invalid repository-relative path|does not resolve|not a file')
        with tempfile.TemporaryDirectory() as outside:
            external = Path(outside)/'external.py'
            external.touch()
            (self.workspace/'tools/fpgatool/examples/escape.py').symlink_to(external)
            self.rejected(BOARD.replace(original, 'tools/fpgatool/examples/escape.py'), 'escapes workspace')
        self.write('tools/fpgatool/build/example.py', '')
        self.rejected(BOARD.replace(original, 'tools/fpgatool/build/example.py'), 'generated or private state')
        self.rejected(BOARD.replace('inputs = ["tools/fpgatool/examples"]', 'inputs = ["docs/evidence.md"]'), 'covered by design.inputs')
        self.rejected(BOARD.replace('docs/evidence.md', 'docs/missing.md'), 'does not resolve')
        self.rejected(BOARD.replace('inputs = ["tools/fpgatool/examples"]', 'inputs = []'), 'at least one')

    def test_wrong_kind_board_and_backend_combinations(self):
        self.rejected(BOARD.replace('kind = "board"', 'kind = "simulation"'), 'unsupported value')
        self.rejected(BOARD.replace('backend = "fpgatool-openxc7"', 'backend = "fpgatool-hdl"'), 'unsupported value')
        self.rejected(BOARD.replace('board = "basys3"', 'board = "unknown"'), 'does not resolve')
        self.boards['other'] = {'backend': {'type': 'vivado'}}
        self.rejected(BOARD.replace('board = "basys3"', 'board = "other"'), 'unsupported board/backend')
        self.rejected(BOARD.replace('kind = "board"', 'kind = "simulation"').replace('backend = "fpgatool-openxc7"', 'backend = "fpgatool-hdl"'), 'simulation recipes cannot')
        self.rejected(BOARD.split('[[physical.tests]]')[0], 'board target requires physical')

    def test_implementation_and_acceptance_reject_unsupported_options(self):
        cases = [('[implementation]', '[implementation]\ntransforms = ["buffer-bram-inputs"]', 'requires normalize-xc7'),
                 ('[acceptance]', '[implementation.route]\nseed = 0\n[acceptance]', 'expected integer'),
                 ('[acceptance]', '[implementation.route]\nseed = true\n[acceptance]', 'expected integer'),
                 ('[acceptance]', '[implementation.route]\nseed = 1\nrouter = "unknown"\n[acceptance]', 'unknown fields'),
                 ('[implementation]', '[implementation]\ntiming_model = "rfv2-corrected"', 'requires explicit-registers'),
                 ('bitstream = "example"', 'bitstream = "../example"', 'filename stem'),
                 ('synthesis = "auto-pipelined"', 'synthesis = "whatever"', 'unsupported value'),
                 ('max_hold_violations = 0', 'max_hold_violations = 1', 'expected integer'),
                 ('require_device_id = true', 'require_device_id = false', 'requires device identity'),
                 ('board = 100.0', 'board = nan', 'invalid clock frequency'),
                 ('board = 100.0', 'board = true', 'invalid clock frequency'),
                 ('board = 100.0', 'board = 0', 'invalid clock frequency'),
                 ('board = 100.0', '', 'at least one clock role'),
                 ('[acceptance]', '[acceptance]\nchecks = ["unknown"]', 'unsupported value')]
        for old, new, match in cases:
            with self.subTest(new=new):
                self.rejected(BOARD.replace(old, new), match)

    def test_generic_seed_and_explicit_clock_free_contract(self):
        self.write(self.target, BOARD.replace('[acceptance]', '[implementation.route]\nseed = 7\n[acceptance]'))
        self.assertEqual(self.discover().resolve('fpgatool/example').implementation.seed, 7)
        clock_free = BOARD.replace('auto-pipelined', 'explicit-registers').replace('board = 100.0', '').replace('[acceptance]', '[acceptance]\nclock_free = true')
        self.write(self.target, clock_free)
        self.assertTrue(self.discover().resolve('fpgatool/example').acceptance.clock_free)
        self.rejected(clock_free.replace('explicit-registers', 'auto-pipelined'), 'clock_free requires')
        self.rejected(clock_free.replace('[acceptance.clocks]', '[acceptance.clocks]\nboard = 100.0'), 'clock_free requires')

    def test_physical_evidence_types_and_destructive_scope(self):
        recipe = self.discover().resolve('fpgatool/example')
        self.assertEqual(recipe.physical_tests[0].required_evidence, 'physical-human')
        self.rejected(BOARD.replace('kind = "vga"', 'kind = "simulation"'), 'unsupported value')
        self.rejected(BOARD.replace('kind = "vga"', 'kind = "automated"'), 'assertion identifier')
        self.rejected(BOARD.replace('kind = "vga"', 'kind = "vga"\nassertion = "exact-frame"'), 'assertion identifier')
        automatic = BOARD.replace('kind = "vga"', 'kind = "automated"\nassertion = "uart-echo"')
        self.write(self.target, automatic)
        test = self.discover().resolve('fpgatool/example').physical_tests[0]
        self.assertEqual((test.assertion, test.required_evidence), ('uart-echo', 'physical-automated'))
        self.rejected(BOARD.replace('destructive = false', 'destructive = true'), 'explicit operation scopes')
        operation = '\n[[physical.tests.operations]]\nkind = "flash-erase"\nstart = 0x250000\nlength = 0x10000\neffect = "Erase an authorized scratch sector."\n'
        self.rejected(BOARD + operation, 'nondestructive tests')
        destructive = BOARD.replace('destructive = false', 'destructive = true') + operation
        self.write(self.target, destructive)
        test = self.discover().resolve('fpgatool/example').physical_tests[0]
        self.assertTrue(test.destructive)
        self.assertEqual((test.operations[0].start, test.operations[0].length), (0x250000, 0x10000))
        for old, new, match in [('start = 0x250000', 'start = 0x10000', 'expected integer'),
                                 ('start = 0x250000', 'start = 0x250001', 'whole erase blocks'),
                                 ('length = 0x10000', 'length = 0x400000', 'expected integer'),
                                 ('kind = "flash-erase"', 'kind = "shell"', 'unsupported value')]:
            with self.subTest(new=new):
                self.rejected(destructive.replace(old, new), match)
        self.rejected(BOARD + BOARD[BOARD.index('[[physical.tests]]'):], 'duplicate array entries')

    def test_preparation_is_explicit_trusted_and_never_discovered_by_execution(self):
        marker = self.workspace/'executed'
        self.write('tools/fpgatool/targets/example/prepare.py', f'from pathlib import Path\nPath({str(marker)!r}).touch()\n')
        prepared = BOARD.replace('entry = "tools/fpgatool/examples/example.py"\ninputs = ["tools/fpgatool/examples"]',
            'inputs = ["tools/fpgatool/targets/example/prepare.py"]\n[design.prepare]\nscript = "tools/fpgatool/targets/example/prepare.py"\ngenerated_entry = "staged/example.py"')
        self.write(self.target, prepared)
        self.write('nix/targets/fpgatool/capture.nix', SIM)
        with mock.patch.object(subprocess, 'run') as run:
            registry = self.discover()
            self.assertFalse(marker.exists())
            self.assertIsNone(recipes.preparation_command(registry, 'fpgatool/capture', trusted=False, attempt='test'))
            with self.assertRaisesRegex(recipes.RecipeError, 'explicit trust'):
                recipes.preparation_command(registry, 'fpgatool/example', trusted=False, attempt='test')
            with self.assertRaisesRegex(recipes.RecipeError, 'unknown target'):
                recipes.preparation_command(registry, 'missing', trusted=True, attempt='test')
            with self.assertRaisesRegex(recipes.RecipeError, 'invalid preparation attempt'):
                recipes.preparation_command(registry, 'fpgatool/example', trusted=True, attempt='../test')
            argv = recipes.preparation_command(registry, 'fpgatool/example', trusted=True, attempt='test')
            self.assertEqual(argv, [sys.executable, str(self.workspace/'tools/fpgatool/targets/example/prepare.py'), 'test'])
            run.assert_not_called()
        self.assertFalse(marker.exists())
        self.rejected(prepared.replace('generated_entry = "staged/example.py"', 'generated_entry = "../example.py"'), 'invalid repository-relative path')
        self.rejected(prepared.replace('[design.prepare]', '[design.prepare]\ntrusted = true'), 'unknown fields')
        self.rejected(prepared.replace('[design]', '[design]\nentry = "tools/fpgatool/examples/example.py"'), 'exactly one')
        self.write('projects/other/prepare.py', '')
        self.rejected(prepared.replace('tools/fpgatool/targets/example/prepare.py', 'projects/other/prepare.py'), 'owned by the target project')

    def test_cache_paths_and_resolved_aliases_are_rejected(self):
        for component in ('.cache', '__pycache__', 'out', '.pgc', '.todos', '.migration-backups'):
            with self.subTest(component=component):
                relative = f'tools/fpgatool/{component}/source.py'
                file = self.write(relative, '')
                alias = self.workspace/'tools/fpgatool/examples/cache-alias.py'
                alias.symlink_to(file)
                for value in (relative, 'tools/fpgatool/examples/cache-alias.py'):
                    self.rejected(BOARD.replace('tools/fpgatool/examples/example.py', value),
                                  'generated or private state')
                alias.unlink()

    def test_raster_requires_all_four_clock_roles_at_correct_frequencies(self):
        import copy
        registry, projection = nix_targets.discover(recipes.WORKSPACE)
        recipe = registry.resolve('raster-engine')
        self.assertEqual(dict(recipe.acceptance.clocks), dict(recipes.RASTER_CLOCKS))
        for role, mhz in recipes.RASTER_CLOCKS:
            for replacement in (None, mhz + 1):
                with self.subTest(role=role, replacement=replacement):
                    raw = copy.deepcopy(projection[recipe.id])
                    clocks = raw['acceptance']['clocks']
                    if replacement is None:
                        del clocks[role]
                    else:
                        clocks[role] = replacement
                    with self.assertRaisesRegex(recipes.RecipeError, 'JTAG DRCK 12 MHz'):
                        nix_targets.validate_projection(recipes.WORKSPACE, {recipe.id: raw})

    def test_removed_class_is_not_a_live_recipe_field(self):
        self.rejected(BOARD.replace('kind = "board"', 'kind = "board"\nclass = "candidate"'), 'unknown fields: class')

    def test_kitchen_sink_cutover_resolves_one_canonical_recipe(self):
        registry = recipes.discover_recipes()
        composed = registry.resolve('fpgatool/kitchen-sink-composed')
        for spelling in ('fpgatool/kitchen-sink-demo', 'kitchen-sink-demo',
                         'kitchen-sink-composed', 'kitchen-sink'):
            self.assertIs(registry.resolve(spelling), composed)
        self.assertEqual(composed.machine, 'kitchen-sink-bars')

        self.assertIsNone(composed.entry)
        reference = registry.resolve('fpgatool/kitchen-sink-monolithic')
        self.assertEqual(reference.entry, recipes.WORKSPACE/'tools/fpgatool/examples/kitchen_sink_demo.py')
        self.assertIsNone(reference.machine)

        self.assertNotIn('fpgatool/kitchen-sink-demo', [r.id for r in registry.recipes])

    def test_qualified_aliases_are_direct_and_cannot_collide_or_cycle(self):
        self.write(self.target, BOARD.replace('kind = "board"', 'aliases = ["fpgatool/old"]\nkind = "board"'))
        self.assertEqual(self.discover().resolve('fpgatool/old').id, 'fpgatool/example')
        for alias in ('fpgatool/example', 'fpgatool/old'):
            with self.subTest(alias=alias):
                self.write('nix/targets/fpgatool/capture.nix', SIM.replace('kind = "simulation"', f'aliases = ["{alias}"]\nkind = "simulation"'))
                with self.assertRaisesRegex(recipes.RecipeError, 'duplicate target ID or alias'):
                    self.discover()
        self.write(self.target, BOARD.replace('kind = "board"', 'aliases = ["fpgatool/capture"]\nkind = "board"'))
        self.write('nix/targets/fpgatool/capture.nix', SIM.replace('kind = "simulation"', 'aliases = ["fpgatool/example"]\nkind = "simulation"'))
        with self.assertRaisesRegex(recipes.RecipeError, 'duplicate target ID or alias'):
            self.discover()
        for invalid in ('fpgatool//extra', 'fpgatool/../example', 'fpgatool/'):
            self.rejected(BOARD.replace('kind = "board"', f'aliases = ["{invalid}"]\nkind = "board"'), 'invalid alias|invalid identifier|nonempty string')

    def test_checked_in_recipes_preserve_production_contract(self):
        registry = recipes.discover_recipes()
        raster = registry.resolve('raster-engine')
        self.assertEqual(raster.id, 'raster-engine/runtime')
        self.assertEqual(raster.implementation.seed, 4)
        self.assertEqual(raster.implementation.transforms, ('pad-bram-data-lanes', 'normalize-xc7', 'buffer-bram-inputs'))
        self.assertEqual(raster.implementation.bitstream, 'raster-rounded-1080p60-basys3')
        self.assertEqual(raster.acceptance.max_hold_violations, 0)
        self.assertTrue(any(test.destructive for test in raster.physical_tests))
        self.assertTrue(all(test.required_evidence == 'physical-human' for test in raster.physical_tests))
        self.assertEqual(registry.resolve('fpgatool/uart-echo').physical_tests[0].required_evidence, 'physical-automated')
        self.assertEqual(registry.resolve('fpgatool/uart-text-capture').kind, 'simulation')
        for name, clock in (('480p', ('board', 100.0)), ('600p', ('pixel', 40.0)),
                            ('720p', ('pixel', 74.25)), ('1080p', ('pixel', 148.5))):
            recipe = registry.resolve(f'examples/vga-{name}-bars')

            self.assertEqual(dict(recipe.acceptance.clocks), dict([clock]))
            self.assertEqual(recipe.physical_tests[0].required_evidence, 'physical-human')
            self.assertFalse(recipe.physical_tests[0].destructive)
            self.assertEqual(set(recipe.qualification.checks), {'vga-test-bars-native', 'vga-compiler-elaboration', 'vga-pixel-clock-native'})


if __name__ == '__main__':
    unittest.main()
