"""Developer interface, exact transfers and fail-closed lease lifecycle."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import fpgatool
import nix_developer as dev
import nix_execution as nx
import storage_policy as sp
from bounded_podman import monitor_bounded_command

BLINK = '.#packages.x86_64-linux.examples--blink--elaborate'
DRV = '/nix/store/'+'a'*32+'-blink.drv'
SRC = '/nix/store/'+'b'*32+'-source'


class DeveloperTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.workspace = self.home/'worktree'
        self.workspace.mkdir()
        self.backing = self.home/'machine.raw'
        self.backing.touch()
        self.mock('storage_policy.Path.home', return_value=self.home)
        self.mock('nix_developer.nx.podman_storage', return_value=(None, self.backing))
        self.mock('nix_developer.inventory', return_value={'accounting_complete': True})
        self.root = sp.capacity_lease_path()

    def mock(self, target, **kwargs):
        p = patch(target, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def test_nested_developer_build_does_not_reset_allocation_counters(self):
        from contextlib import nullcontext
        admission=Mock(initial={'observed_growth_bytes':1024})
        admission.reservation.lock_scratch.return_value=nullcontext()
        with (patch.object(dev.platform,'system',return_value='Darwin'),
              patch.object(dev.platform,'machine',return_value='x86_64'),
              patch.object(dev,'start_machine'),
              patch.object(dev.nx,'verify_machine_connection'),
              patch.object(dev.nx,'podman_json',return_value=[]),
              patch.object(dev,'evaluate',side_effect=ValueError('stop before execution'))):
            with self.assertRaisesRegex(ValueError,'stop before execution'):
                dev.build(self.workspace,BLINK,None,60,'default',admission=admission)
        admission.begin.assert_not_called()
        admission.check.assert_called_once()

    def test_cli_preserves_existing_build_and_exposes_production(self):
        parser = fpgatool.parser()
        for command in ('build', 'build-prod'):
            args = parser.parse_args([command, 'blink.py', '--comb'])
            self.assertEqual(args.source, 'blink.py')
            self.assertTrue(args.comb)
        args = parser.parse_args(['build', BLINK, '--seconds', '60', '--no-export', '-L'])
        with patch.object(dev, 'build') as build:
            self.assertEqual(dev.run_cli(args, args.source), 0)
            build.assert_called_once_with(dev.ROOT, BLINK, None, 60, 'default', export=False)
        for argv in (['build-prod', BLINK], ['build', BLINK, '--comb'], ['build', 'blink.py', '--seconds', '30']):
            with self.assertRaises(SystemExit):
                parser.parse_args(argv)

    def test_generated_inputs_precede_developer_snapshot(self):
        from generate_inputs import ClosureError
        args = fpgatool.parser().parse_args(['build', BLINK])
        order = Mock()
        with patch('generate_inputs.prepare_build_inputs', order.prepare), patch.object(dev, 'build', order.build):
            self.assertEqual(dev.run_cli(args, BLINK), 0)
        self.assertEqual([call[0] for call in order.mock_calls], ['prepare', 'build'])
        with patch('generate_inputs.prepare_build_inputs', side_effect=ClosureError('unresolved import')), patch.object(dev, 'build') as build:
            self.assertEqual(dev.run_cli(args, BLINK), 1)
            build.assert_not_called()

    def test_no_explicit_bound_required_for_uncharacterized_package(self):
        ref = '.#packages.x86_64-linux.arbitrary-stage'
        args = fpgatool.parser().parse_args(['build', ref])
        with patch.object(dev, 'build') as build:
            self.assertEqual(dev.run_cli(args, ref), 0)
            build.assert_called_once_with(dev.ROOT, ref, None, None, 'default', export=True)

    def test_contention_does_not_modify_existing_lease_even_if_empty(self):
        self.root.mkdir(parents=True)
        for data in (None, b'other owner'):
            if data is not None:
                (self.root/'owner.txt').write_bytes(data)
            with self.assertRaisesRegex(ValueError, 'already held'):
                with dev.lease(self.workspace, dev.DEFAULT_PEAK):
                    self.fail('entered unrelated lease')
            self.assertTrue(self.root.is_dir())
            self.assertEqual((self.root/'owner.txt').exists(), data is not None)
            if data is not None:
                self.assertEqual((self.root/'owner.txt').read_bytes(), data)

    def test_reconciliation_on_success_and_normal_failure(self):
        for fail in (False, True):
            try:
                with dev.lease(self.workspace, dev.DEFAULT_PEAK) as (release, digest, backing):
                    self.assertEqual(backing, self.backing)
                    sp.read_capacity_owner(digest)
                    if fail:
                        raise RuntimeError('test failure')
            except RuntimeError:
                self.assertTrue(fail)
            self.assertFalse(self.root.exists())
        receipts = [json.loads(p.read_text()) for p in (self.root.parent/'developer-reconciliation').glob('*.json')]
        self.assertEqual({x['status'] for x in receipts}, {'complete', 'failed'})
        self.assertTrue(all('host_available_bytes' in x for x in receipts))

    def test_changed_owner_never_released(self):
        with self.assertRaisesRegex(ValueError, 'missing or changed'):
            with dev.lease(self.workspace, dev.DEFAULT_PEAK):
                (self.root/'owner.txt').write_text('{"token":"different"}')
        self.assertEqual((self.root/'owner.txt').read_text(), '{"token":"different"}')

    def test_unresolved_marker_prevents_release_on_interrupt(self):
        with self.assertRaisesRegex(ValueError, 'unresolved Nix execution'):
            with dev.lease(self.workspace, dev.DEFAULT_PEAK):
                nx.create_marker('test', self.workspace, 'host-evaluation')
                raise KeyboardInterrupt()
        self.assertTrue(self.root.exists())
        self.assertTrue(sp.nix_execution_marker().exists())

    def test_insufficient_external_capacity_never_starts_builder(self):
        from contextlib import contextmanager
        @contextmanager
        def guard(*args):
            yield Mock()
        with patch('build_guard.build_guard', guard), patch.object(dev.platform, 'system', return_value='Darwin'), patch.object(dev.platform, 'machine', return_value='x86_64'), patch.object(dev.nx, 'active_admission', side_effect=ValueError('external backing free-space')), patch.object(dev, 'start_machine') as start:
            with self.assertRaisesRegex(ValueError, 'external backing free-space'):
                dev.build(self.workspace, BLINK, None, 60, 'default')
            start.assert_not_called()

    def test_missing_locked_input_refuses_before_evaluation(self):
        (self.workspace/'flake.lock').write_text(json.dumps({'nodes': {'root': {}, 'input': {'locked': {'type': 'github', 'narHash': 'sha256-test'}}}}))
        with patch.object(dev, 'command_output', side_effect=[SRC+'\n', SRC+'\n']) as cmd:
            with self.assertRaisesRegex(ValueError, 'unavailable; provision separately'):
                dev.check_pinned_inputs(self.workspace)
            self.assertEqual(cmd.call_count, 2)

    def test_guest_missing_paths_must_be_subset(self):
        attempt = self.workspace
        def host(*args, **kwargs):
            p = attempt/'graph'; p.write_text(DRV+'\n'); return p
        def phase(*args, **kwargs):
            (attempt/'missing.log').write_text(SRC+'\n')
        with patch.object(dev, 'host_command', side_effect=host):
            with self.assertRaisesRegex(ValueError, 'unexpected missing paths'):
                dev.prepare_transfer(phase, Mock(), attempt, 'image', 'mount', {'derivation': DRV})

    def test_binary_stdout_and_diagnostics_separate_and_bounded(self):
        command = [sys.executable, '-c', 'import sys; sys.stdout.buffer.write(bytes(range(256))); sys.stderr.write("diagnostic")']
        out = self.workspace/'out'; err = self.workspace/'err'
        monitor_bounded_command(command, out, lambda: None, seconds=5, log_limit=256, stderr_log=err, process_group=True).check_returncode()
        self.assertEqual(out.read_bytes(), bytes(range(256)))
        self.assertEqual(err.read_text(), 'diagnostic')
        with self.assertRaisesRegex(ValueError, 'byte limit'):
            monitor_bounded_command(command, self.workspace/'small', lambda: None, seconds=5, log_limit=5, process_group=True)

    def test_monitor_interrupt_kills_child(self):
        command = [sys.executable, '-c', 'import time; time.sleep(60)']
        with self.assertRaises(KeyboardInterrupt):
            monitor_bounded_command(command, self.workspace/'interrupt', Mock(side_effect=KeyboardInterrupt), seconds=5, process_group=True)


if __name__ == '__main__':
    unittest.main()
