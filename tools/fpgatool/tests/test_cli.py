"""The public command tree exposes and enforces command-specific options."""
import contextlib
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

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

    def test_root_lists_all_commands_without_command_options(self):
        help_text = self.help()
        for name in ('test', 'build', 'sim', 'targets', 'describe', 'run', 'load',
                     'program', 'program-data', 'program-file', 'qualify',
                     'qualify-physical', 'qualify-observe', 'lease', 'storage', 'doctor', 'shell'):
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
        with patch('targets.registry_for', side_effect=AssertionError('help discovered recipes')):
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

    def test_required_inputs_and_unrelated_flags_are_rejected(self):
        for argv in (
            ('build',), ('run',), ('sim',), ('load',), ('program',), ('program-data',),
            ('program-file',), ('describe',), ('lease',), ('storage',),
            ('test', 'blink.py'), ('shell', 'blink.py'), ('targets', 'blink.py'),
            ('build', 'blink.py', '--frames', '1'), ('sim', 'blink.py', '--comb'),
            ('load', 'blink.bit', '--offset', '0x230000'),
            ('program-file', 'a.txt', '--offset', '0x230000'),
            ('run', '--target', 'blink'), ('qualify', '--all'),
            ('qualify-physical', '--record', 'record.json'),
            ('lease', 'checkout', '--thread-id', 'thread'), ('lease', 'status', '--thread-id', 'thread'),
            ('storage', 'plan'), ('storage', 'guest', '--capacity-owner-sha256', 'owner', '--pressure'),
            ('storage', 'admit', '--capacity-owner-sha256', 'owner'),
        ):
            with self.subTest(argv=argv):
                self.rejected(*argv)

    def test_dependent_options_are_validated_before_execution(self):
        with patch('targets.registry_for', side_effect=AssertionError('invalid command discovered recipes')):
            for argv in (
                ('build', 'blink.py', '--target', 'blink'),
                ('build', '--target', 'blink', '--comb'),
                ('build', 'blink.py', '--engine', 'nix'),
                ('build', '--target', 'blink', '--engine', 'nix', '--backend', 'openxc7'),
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

    def test_valid_option_defaults_and_order(self):
        for argv in (('build', 'blink.py', '--comb'), ('build', '--comb', 'blink.py')):
            args = self.parse(*argv)
            self.assertTrue(args.comb)
            self.assertEqual(args.source, 'blink.py')
            self.assertEqual(args.board, fpgatool.DEFAULT_BOARD)
        self.assertEqual(self.parse('doctor').source, str(fpgatool.DEFAULT_SOURCE))
        self.assertEqual(self.parse('sim', 'blink.py').uart_baud, 115200)
        self.assertEqual(self.parse('program-data', 'data.bin').reload_timeout, 3)
        args = self.parse('program-data', '--live', '--reload', 'data.bin', '--reload-timeout', '8')
        self.assertEqual(args.reload_timeout, 8)
        self.assertEqual(self.parse('program-file', 'data.bin').type, 'text')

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
