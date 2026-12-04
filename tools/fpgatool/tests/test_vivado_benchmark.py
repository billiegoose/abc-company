from contextlib import nullcontext
from pathlib import Path
import runpy
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock


BENCHMARK = runpy.run_path(str(Path(__file__).resolve().parents[3] /
                               'projects/raster-engine/scripts/vivado-benchmark/run.py'))


class GuestWorkdirTests(unittest.TestCase):
    def setUp(self):
        self.guest = Mock()
        self.guest.build = Path(self.enterContext(TemporaryDirectory()))
        self.guest.staged = self.guest.build / 'vivado-inputs'
        self.recovery = self.guest.build / 'guest-recovery.txt'
        self.directory = '/var/tmp/abc-raster-benchmark.abcdefgh'

    def test_failed_guest_transfer_keeps_recovery_path(self):
        for failure in (subprocess.CalledProcessError(1, 'cp'),
                        subprocess.TimeoutExpired('cp', 30), KeyboardInterrupt()):
            def machine(command, *args, **kwargs):
                if command == 'mktemp':
                    return Mock(stdout=self.directory + '\n')
                if command == 'sh':
                    self.assertEqual(self.recovery.read_text(), self.directory + '\n')
                    raise failure

            with self.subTest(failure=type(failure).__name__):
                self.guest.reset_mock()
                self.guest.machine.side_effect = machine
                with self.assertRaises(type(failure)) as caught:
                    with BENCHMARK['guest_workdir'](self.guest, nullcontext, True):
                        pass
                self.assertIs(caught.exception, failure)
                self.assertIn(self.directory, caught.exception.__notes__[0])
                self.assertEqual(self.recovery.read_text(), self.directory + '\n')
                self.assertEqual([call.args[0] for call in self.guest.machine.call_args_list],
                                 ['mktemp', 'cp', 'sh'])
                self.guest.collect.assert_not_called()

    def test_failed_host_publication_keeps_guest_reports(self):
        self.guest.machine.return_value.stdout = self.directory + '\n'
        self.guest.collect.side_effect = OSError('host rename failed')
        with self.assertRaisesRegex(OSError, 'host rename failed'):
            with BENCHMARK['guest_workdir'](self.guest, nullcontext, True):
                pass
        self.assertEqual(self.recovery.read_text(), self.directory + '\n')
        self.assertEqual([call.args[0] for call in self.guest.machine.call_args_list],
                         ['mktemp', 'cp', 'sh'])

    def test_successful_collection_cleans_guest_even_after_batch_failure(self):
        def machine(command, *args, **kwargs):
            if command == 'mktemp':
                return Mock(stdout=self.directory + '\n')
            if command == 'rm':
                self.guest.collect.assert_called_once_with(BENCHMARK['REPORTS'])
                self.assertEqual(self.recovery.read_text(), self.directory + '\n')

        self.guest.machine.side_effect = machine
        with self.assertRaisesRegex(RuntimeError, 'batch failed'):
            with BENCHMARK['guest_workdir'](self.guest, nullcontext, True) as directory:
                self.assertEqual(directory, self.directory)
                raise RuntimeError('batch failed')
        self.guest.machine.assert_called_with('rm', '-rf', '--', self.directory)
        self.assertFalse(self.recovery.exists())
