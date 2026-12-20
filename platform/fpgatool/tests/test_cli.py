"""The public command tree exposes and enforces command-specific options."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import fpgatool
import qualification
import storage_reclaim


class CommandLineTests(unittest.TestCase):
    def parse(self, *argv):
        return fpgatool.parser().parse_args(list(argv))

    def help(self, *argv):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaises(SystemExit) as error:
            self.parse(*argv, '--help')
        self.assertEqual(error.exception.code, 0)
        return output.getvalue()

    def rejected(self, *argv):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            self.parse(*argv)
        self.assertEqual(error.exception.code, 2)

    def test_checkout_dispatch_allows_verified_native_default_name(self):
        with patch.object(sys, 'argv', ['fpga', 'lease', 'checkout']), \
             patch.object(fpgatool, 'lease_command') as checkout:
            self.assertEqual(fpgatool.main(), 0)
            args = checkout.call_args.args[0]
            self.assertIsNone(args.display_name)
            self.assertIsNone(args.thread_id)
            self.assertFalse(args.shell)
        for option in ('--thread-id', '--display-name'):
            with patch.object(sys, 'argv', ['fpga', 'lease', 'checkout', '--shell', option, 'fixture']), \
                 patch.object(fpgatool, 'lease_command') as checkout, \
                 contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                fpgatool.main()
            self.assertEqual(error.exception.code, 2)
            checkout.assert_not_called()

    def test_root_lists_all_commands_without_command_options(self):
        help_text = self.help()
        for name in ('test', 'build', 'sim', 'targets', 'describe', 'analyze', 'run', 'load',
                     'program', 'program-data', 'program-file', 'qualify',
                     'qualify-physical', 'qualify-observe', 'lease', 'capture', 'storage', 'doctor', 'shell', 'anana'):
            with self.subTest(command=name):
                self.assertRegex(help_text, rf'(?m)^\s+{name}\s+\S')
                self.assertIn(f'usage: fpga {name}', self.help(name))
        for option in ('--target', '--frames', '--offset', '--capacity-owner-sha256'):
            self.assertNotIn(option, help_text)
        self.assertIn('COMMAND --help', help_text)
        with patch.object(sys, 'argv', ['fpga']), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(fpgatool.main(), 0)
        self.assertEqual(out.getvalue(), help_text)

    def test_help_is_specific_and_does_not_discover_recipes(self):
        with patch('nix_targets.discover', side_effect=AssertionError('help discovered recipes')):
            build = self.help('build')
            self.assertIn('SOURCE [options]', build)
            self.assertIn('--target ID [options]', build)
            self.assertIn('named target options:', build)
            self.assertNotIn('--frames', build)
            sim = self.help('sim')
            self.assertIn('HDL simulation options:', sim)
            self.assertIn('Python simulation options:', sim)
            self.assertNotIn('--target', sim)
            self.assertIn('--offset', self.help('program-data'))
            self.assertNotIn('--offset', self.help('program-file'))
            self.assertIn('--serial', self.help('qualify-physical'))
            self.assertNotIn('--serial', self.help('qualify'))
            self.assertIn('--thread-id', self.help('lease', 'checkout'))
            self.assertNotIn('--thread-id', self.help('lease', 'status'))
            self.assertIn('--peak-bytes', self.help('storage', 'preflight'))
            self.assertNotIn('--peak-bytes', self.help('storage', 'plan'))
            self.assertIn('--pressure', self.help('storage', 'plan'))
            self.assertNotIn('--pressure', self.help('storage', 'guest'))

    def test_analysis_options_and_dispatch(self):
        import netlist_analysis
        with patch('nix_targets.discover', side_effect=AssertionError('analysis discovered recipes')),              patch('generate_inputs.prepare_build_inputs', side_effect=AssertionError('analysis prepared inputs')):
            self.assertIn('NETLIST', self.help('analyze'))
            for argv in (('analyze',), ('analyze', 'netlist.json', '--limit', '0'),
                         ('analyze', 'netlist.json', '--limit', '-1'),
                         ('analyze', 'netlist.json', '--text', '--all-endpoints'),
                         ('analyze', 'netlist.json', '--target', 'blink')):
                self.rejected(*argv)
            with patch.object(sys, 'argv', ['fpga', 'analyze', 'netlist.json', '--module', 'component', '--limit', '3']),                  patch.object(netlist_analysis, 'run_cli', return_value=1) as analyze,                  patch.object(fpgatool, 'operator_command', side_effect=AssertionError('analysis touched hardware')):
                self.assertEqual(fpgatool.main(), 1)
                args = analyze.call_args.args[0]
                self.assertEqual((args.netlist, args.module, args.limit), (Path('netlist.json'), 'component', 3))

    def test_required_inputs_and_unrelated_flags_are_rejected(self):
        for argv in (
            ('build',), ('run',), ('sim',), ('load',), ('program',), ('program-data',),
            ('program-file',), ('describe',), ('lease',), ('storage',),
            ('test', 'blink.py'), ('shell', 'blink.py'), ('targets', 'blink.py'),
            ('build', 'blink.py', '--frames', '1'), ('sim', 'blink.py', '--comb'),
            ('load', 'blink.bit', '--offset', '0x230000'),
            ('program-file', 'a.txt', '--offset', '0x230000'),
            ('run', '--target', 'blink'),
            ('qualify-physical', '--record', 'record.json'),
            ('capture', 'invalid-camera'), ('lease', 'status', '--thread-id', 'thread'),
            ('storage', 'plan'), ('storage', 'guest', '--capacity-owner-sha256', 'owner', '--pressure'),
            ('storage', 'admit', '--capacity-owner-sha256', 'owner'),
        ):
            with self.subTest(argv=argv):
                self.rejected(*argv)

    def test_dependent_options_are_validated_before_execution(self):
        with patch('nix_targets.discover', side_effect=AssertionError('invalid command discovered recipes')):
            for argv in (
                ('build', 'blink.py', '--target', 'blink'),
                ('build', '--target', 'blink', '--comb'),
                ('build', '--target', 'blink', '--recipe', 'experiment.nix'),
                ('build-prod', 'probe.py', '--recipe', 'experiment.nix'),
                ('build', 'probe.py', '--stage', 'map'),
                ('build', '--target', 'blink', '--peak-bytes', '100'),
                ('build', 'blink.py', '--capacity-owner-sha256', 'owner'),
                ('sim', 'blink.py', '--vga-mode', '640x480'),
                ('sim', 'blink.py', '--sim-backend', 'python', '--uart-file', 'data.bin'),
                ('sim', 'blink.py', '--sim-backend', 'python', '--capacity-owner-sha256', 'owner'),
                ('sim', 'blink.py', '--uart-baud', '9600'),
                ('program-data', 'data.bin', '--reload'),
                ('program-data', 'data.bin', '--live', '--reload-timeout', '3'),
            ):
                with self.subTest(argv=argv):
                    self.rejected(*argv)

    def test_removed_engine_option_is_rejected_before_discovery(self):
        for argv in (('build', '--target', 'blink'), ('build', 'blink.py'),
                     ('build-prod', '--target', 'blink'), ('run', 'blink.py'),
                     ('targets',), ('describe', 'blink'), ('qualify', '--target', 'blink')):
            self.assertNotIn('--engine', self.help(argv[0]))
            for engine in ('legacy', 'nix'):
                with self.subTest(argv=argv, engine=engine), \
                     patch('nix_targets.discover', side_effect=AssertionError('unexpected discovery')), \
                     patch('generate_inputs.prepare_build_inputs', side_effect=AssertionError('unexpected preparation')), \
                     contextlib.redirect_stderr(io.StringIO()) as stderr, self.assertRaises(SystemExit) as error:
                    self.parse(*argv, '--engine', engine)
                self.assertEqual(error.exception.code, 2)
                self.assertIn('unrecognized arguments: --engine', stderr.getvalue())

    def test_valid_option_defaults_and_order(self):
        for argv in (('build', 'blink.py', '--comb'), ('build', '--comb', 'blink.py')):
            args = self.parse(*argv)
            self.assertTrue(args.comb)
            self.assertEqual(args.source, 'blink.py')
            self.assertEqual(args.board, fpgatool.DEFAULT_BOARD)
        args = self.parse('build', 'probe.py', '--recipe', 'experiment.nix', '--stage', 'map', '--profile', 'raster', '--seconds', '1800')
        self.assertEqual((args.stage, args.profile, args.seconds), ('map', 'raster', 1800))
        self.assertEqual(self.parse('doctor').source, str(fpgatool.DEFAULT_SOURCE))
        self.assertEqual(self.parse('sim', 'blink.py').uart_baud, 115200)
        self.assertEqual(self.parse('program-data', 'data.bin').reload_timeout, 3)
        args = self.parse('program-data', '--live', '--reload', 'data.bin', '--reload-timeout', '8')
        self.assertEqual(args.reload_timeout, 8)
        self.assertEqual(self.parse('program-file', 'data.bin').type, 'text')

    def test_generated_inputs_are_prepared_before_registry_discovery(self):
        from generate_inputs import ClosureError
        for command, check in (('build', False), ('build-prod', True)):
            for target in ('examples/blink', 'examples/blink-vivado'):
                with self.subTest(command=command, target=target):
                    order = Mock()
                    with patch('generate_inputs.prepare_build_inputs', order.prepare), patch('nix_targets.discover', order.registry), patch('source_build.named_recipe', order.resolve):
                        order.registry.return_value = (Mock(), {})
                        args = self.parse(command, '--target', target)
                    self.assertEqual(order.mock_calls[0].kwargs, {'check': check})
                    self.assertEqual(order.mock_calls[1].args, (fpgatool.ROOT.parent.parent,))
                    self.assertEqual(order.mock_calls[2].args, (args._registry_projection[0], args))
        with patch('generate_inputs.prepare_build_inputs', side_effect=ClosureError('stale generated inputs')), patch('nix_targets.discover') as registry:
            self.rejected('build-prod', '--target', 'examples/blink')
            registry.assert_not_called()
        with patch('generate_inputs.prepare_build_inputs') as prepare:
            self.help('build')
            self.help('build-prod')
            self.rejected('build', '--target', 'examples/blink', '--comb')
            self.parse('build', 'blink.py')
            prepare.assert_not_called()
            self.parse('build-prod', 'examples/blink.py', '--backend', 'vivado')
            prepare.assert_not_called()

    def test_build_regenerates_and_production_rejects_stale_or_missing_inputs(self):
        import generate_inputs as generated
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp).resolve()
            target = workspace / generated.GENERATED_TARGETS[0][0]
            target.parent.mkdir(parents=True)
            target.write_text('{ design.entry = "entry.py"; }\n')
            (workspace / 'entry.py').write_text('import local\n')
            (workspace / 'local.py').write_text('')
            output = target.with_name('_inputs.nix')
            with patch.object(fpgatool, 'ROOT', workspace / 'platform/fpgatool'), \
                 patch.object(generated, 'GENERATED_TARGETS', generated.GENERATED_TARGETS[:1]), \
                 patch.object(generated, 'SHARED_IMPORT_ROOTS', ()), \
                 patch('generate_inputs.subprocess.check_output', return_value='entry.py'), \
                 patch('nix_targets.discover', return_value=(Mock(), {})) as registry, \
                 patch('source_build.named_recipe'), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.rejected('build-prod', '--target', 'examples/blink')
                self.assertFalse(output.exists())
                registry.assert_not_called()
                self.parse('build', '--target', 'examples/blink')
                self.assertIn(b'local.py', output.read_bytes())
                original = output.read_bytes()
                stamp = output.stat().st_mtime_ns
                self.parse('build-prod', '--target', 'examples/blink-vivado')
                self.assertEqual(output.stat().st_mtime_ns, stamp)
                (workspace / 'entry.py').write_text('import extra\n')
                (workspace / 'extra.py').write_text('')
                registry.reset_mock()
                self.rejected('build-prod', '--target', 'examples/blink-vivado')
                self.assertEqual(output.read_bytes(), original)
                registry.assert_not_called()
                self.parse('build', '--target', 'examples/blink-vivado')
                self.assertIn(b'extra.py', output.read_bytes())
                self.assertNotIn(b'local.py', output.read_bytes())
                self.parse('build-prod', '--target', 'examples/blink')

    def test_application_and_camera_command_families_coexist(self):
        for action in ('register-app', 'revoke-app', 'list-apps'):
            argv = ['fpga', 'lease', action] + ([] if action == 'list-apps' else ['raster-engine'])
            with patch.object(sys, 'argv', argv), patch.object(fpgatool, 'lease_command') as dispatch:
                self.assertEqual(fpgatool.main(), 0)
                dispatch.assert_called_once()
                self.assertEqual(dispatch.call_args.args[0].action, action)
                if action != 'list-apps':
                    self.assertEqual(dispatch.call_args.args[0].name, 'raster-engine')
        for camera in ('board', 'monitor'):
            with patch.object(sys, 'argv', ['fpga', 'capture', camera]), patch.object(fpgatool, 'capture_command') as dispatch:
                self.assertEqual(fpgatool.main(), 0)
                dispatch.assert_called_once_with(camera)

    def test_nested_and_qualification_dispatch(self):
        with patch.object(sys, 'argv', ['fpga', 'lease', 'checkout', '--thread-id', 'thread', '--display-name', 'Title']), patch.object(fpgatool, 'lease_command') as lease:
            self.assertEqual(fpgatool.main(), 0)
            self.assertEqual(lease.call_args.args[0].thread_id, 'thread')
        with patch.object(sys, 'argv', ['fpga', 'storage', 'preflight', '--capacity-owner-sha256', 'owner', '--peak-bytes', '100']), patch.object(storage_reclaim, 'preflight', return_value=[]) as preflight, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(fpgatool.main(), 0)
            preflight.assert_called_once_with(storage_reclaim.ROOT, 'owner', 100)
        with patch.object(sys, 'argv', ['fpga', 'qualify', '--all', '--capacity-owner-sha256', 'owner']), patch.object(qualification, 'matrix', return_value=0) as matrix:
            self.assertEqual(fpgatool.main(), 0)
            self.assertTrue(matrix.call_args.args[1].all_targets)
        with patch.object(sys, 'argv', ['fpga', 'qualify-physical', '--record', 'record.json', '--serial', 'serial']), patch.object(qualification, 'load_and_check', return_value=0) as physical:
            self.assertEqual(fpgatool.main(), 0)
            self.assertEqual(physical.call_args.args[1:4], (Path('record.json').absolute(), 'serial', None))
            self.assertFalse(physical.call_args.kwargs['authorize_flash_register'])
        with patch.object(sys, 'argv', ['fpga', 'qualify-observe', '--record', 'record.json', '--bitstream', 'demo.bit', '--test', 'led', '--verdict', 'passed', '--observation', 'LED lit']), patch.object(qualification, 'record_observation', return_value=0) as observe:
            self.assertEqual(fpgatool.main(), 0)
            self.assertEqual(observe.call_args.args[3:], ('led', 'passed', 'LED lit'))


if __name__ == '__main__':
    unittest.main()
