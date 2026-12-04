from contextlib import nullcontext
from pathlib import Path
import runpy
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from vivado_backend import transfer_bytes


BENCHMARK = runpy.run_path(str(Path(__file__).resolve().parents[3] /
                               'projects/raster-engine/scripts/vivado-benchmark/run.py'))


class GuestWorkdirTests(unittest.TestCase):
    def setUp(self):
        self.guest = Mock()
        self.guest.build = Path(self.enterContext(TemporaryDirectory()))
        self.guest.staged = self.guest.build / 'vivado-inputs'
        self.guest.staged.mkdir()
        self.recovery = self.guest.build / 'guest-recovery.txt'
        self.directory = '/var/tmp/abc-raster-benchmark.abcdefgh'
        self.guest.machine.side_effect = self.machine

    def machine(self, command, *args, **kwargs):
        if command == 'mktemp':
            return Mock(stdout=self.directory + '\n')
        if command == 'sh' and args[2] == 'measure-reports':
            return Mock(stdout='512\n53137142\n')

    def machine_steps(self):
        return [call.args[3] if call.args[0] == 'sh' else call.args[0]
                for call in self.guest.machine.call_args_list]

    def test_failed_guest_transfer_keeps_recovery_path(self):
        for failure in (subprocess.CalledProcessError(1, 'cp'),
                        subprocess.TimeoutExpired('cp', 30), KeyboardInterrupt()):
            def machine(command, *args, **kwargs):
                if command == 'sh' and args[2] == 'collect-reports':
                    self.assertEqual(self.recovery.read_text(), self.directory + '\n')
                    raise failure
                return self.machine(command, *args, **kwargs)

            with self.subTest(failure=type(failure).__name__):
                self.guest.reset_mock()
                self.guest.machine.side_effect = machine
                with self.assertRaises(type(failure)) as caught:
                    with BENCHMARK['guest_workdir'](self.guest, nullcontext, True):
                        pass
                self.assertIs(caught.exception, failure)
                self.assertIn(self.directory, caught.exception.__notes__[0])
                self.assertEqual(self.recovery.read_text(), self.directory + '\n')
                self.assertEqual(self.machine_steps(), ['mktemp', 'cp', 'measure-reports', 'collect-reports'])
                self.guest.collect.assert_not_called()

    def test_report_transfer_respects_host_storage_after_batch_failure(self):
        self.guest.reservation.check_scratch.side_effect = ValueError('report transfer exceeds reservation')
        with self.assertRaisesRegex(ValueError, 'report transfer exceeds reservation') as caught:
            with BENCHMARK['guest_workdir'](self.guest, nullcontext, True):
                raise ValueError('batch exhausted reservation')
        self.guest.reservation.check_scratch.assert_called_once_with(
            self.guest.staged.resolve(), transfer_bytes([512, 53137142]))
        self.assertEqual(self.machine_steps(), ['mktemp', 'cp', 'measure-reports'])
        self.guest.collect.assert_not_called()
        self.assertEqual(self.recovery.read_text(), self.directory + '\n')
        self.assertIn(self.directory, caught.exception.__notes__[0])

    def test_failed_host_publication_keeps_guest_reports(self):
        self.guest.collect.side_effect = OSError('host rename failed')
        with self.assertRaisesRegex(OSError, 'host rename failed'):
            with BENCHMARK['guest_workdir'](self.guest, nullcontext, True):
                pass
        self.assertEqual(self.recovery.read_text(), self.directory + '\n')
        self.assertEqual(self.machine_steps(), ['mktemp', 'cp', 'measure-reports', 'collect-reports'])

    def test_successful_collection_cleans_guest_even_after_batch_failure(self):
        def machine(command, *args, **kwargs):
            if command == 'rm':
                self.guest.collect.assert_called_once_with(BENCHMARK['REPORTS'])
                self.assertEqual(self.recovery.read_text(), self.directory + '\n')
            return self.machine(command, *args, **kwargs)

        self.guest.machine.side_effect = machine
        with self.assertRaisesRegex(RuntimeError, 'batch failed'):
            with BENCHMARK['guest_workdir'](self.guest, nullcontext, True) as directory:
                self.assertEqual(directory, self.directory)
                raise RuntimeError('batch failed')
        self.guest.machine.assert_called_with('rm', '-rf', '--', self.directory)
        self.assertFalse(self.recovery.exists())
