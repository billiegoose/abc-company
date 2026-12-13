"""Exercise admission and cleanup without opening USB, JTAG or UART."""
from argparse import Namespace
from contextlib import nullcontext, redirect_stdout, redirect_stderr
import io
import json
import os
import time
from pathlib import Path
import signal
import socket
import subprocess
import stat
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import applepie
import fpgatool
from scripts import send_uart
from programming.live_flash import Mailbox, flash_grant, program_live_data
from programming.mini_filesystem import JtagSpiFlash
from examples.hardware.live_flash_protocol import BEGIN, BUSY, GRANTED, MAGIC, READY, RELEASE
from qualification_physical import board_lease, QualificationError


class BrokerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.app = self.home / 'APPLEPIE'
        self.app.mkdir(mode=0o700)
        self.lock = self.home / '.yardmaster/resources/abc-company/basys3.lock'
        self.bitstream = self.home / 'test.bit'
        self.bitstream.touch()
        self.lease, self.work, self.epoch = (str(uuid4()) for _ in range(3))
        self.env = dict(PGC_SESSION_ID='test-session')
        # Evaluate the real board projection before mocking the global Popen.
        board = fpgatool.board_config('basys3')
        for fixture in (patch.object(fpgatool, 'board_config', return_value=board),
                        patch.dict('os.environ', self.env, clear=True),
                        patch('applepie.Path.home', return_value=self.home),
                        patch('applepie.app_directory', return_value=self.app),
                        patch.object(fpgatool, 'require_tool', return_value='loader'),
                        patch('applepie.request', side_effect=self.reply),
                        patch('applepie.subprocess.Popen'),
                        patch('applepie.os.killpg', side_effect=ProcessLookupError)):
            fixture.start()
            self.addCleanup(fixture.stop)
        self.request = applepie.request
        self.process = applepie.subprocess.Popen
        self.child = self.process.return_value
        self.child.communicate.return_value = (None, None)
        self.child.returncode = 0
        def fake_programmer(*args, **kwargs):
            stream = kwargs.get('stdout')
            if hasattr(stream, 'write'):
                stream.write('ir: 1 isc_done 1 isc_ena 0 init 1 done 1\n')
                stream.flush()
            return self.child
        self.process.side_effect = fake_programmer

    def reply(self, session, command, **fields):
        self.assertEqual(session, 'test-session')
        if command == 'status':
            return dict(lease_status=dict(checkout_epoch=self.epoch, authorized=True))
        if command == 'checkout':
            self.assertEqual(fields['thread_id'], 'test-thread')
            self.assertEqual(fields['display_name'], 'Test thread')
            self.assertEqual(fields['checkout_epoch'], self.epoch)
            return dict(lease_token=self.lease)
        self.assertEqual(fields['lease_token'], self.lease)
        if command == 'begin_operation':
            return dict(operation_token=self.work)
        if command == 'finish_operation':
            self.assertEqual(fields['operation_token'], self.work)
        return {}

    def checkout(self):
        output = io.StringIO()
        with redirect_stdout(output):
            applepie.lease_command(Namespace(action='checkout', thread_id='test-thread',
                                            display_name='Test thread'))
        self.assertEqual(output.getvalue(), 'Checked out\n')
        return next((self.app / 'fpga-sessions').glob('*.json'))

    def load(self):
        with redirect_stdout(io.StringIO()):
            fpgatool.load_bitstream('basys3', self.bitstream)

    def test_typed_programming_actions_and_exact_retry(self):
        self.checkout()
        records = []
        lost = {'begin_activity', 'end_activity'}
        def broker(session, command, **fields):
            if command in ('begin_activity', 'end_activity'):
                records.append((command, dict(fields)))
                if command in lost:
                    lost.remove(command)
                    raise applepie.LeaseError('lost reply')
            return self.reply(session, command, **fields)
        self.request.side_effect = broker
        self.load()
        self.process.assert_called_once()
        self.assertEqual(records[0], records[1])
        self.assertEqual(records[2], records[3])
        self.assertEqual(records[0][1]['activity_id'], records[2][1]['activity_id'])
        self.assertEqual(records[0][1]['kind'], 'configuration_sram')
        self.assertEqual(records[0][1]['filename'], self.bitstream.name)
        self.assertEqual(records[2][1]['outcome'], 'successful')
        self.assertEqual(records[2][1]['evidence'], 'fpga_done')
        self.assertFalse(self.lock.exists())

    def test_journal_denial_prevents_programming_and_completion_loss_retains_lock(self):
        self.checkout()
        def broker(session, command, **fields):
            if command == 'begin_activity':
                raise applepie.Denied('stale_operation')
            return self.reply(session, command, **fields)
        self.request.side_effect = broker
        with redirect_stderr(io.StringIO()), self.assertRaises(applepie.Denied):
            self.load()
        self.process.assert_not_called()
        self.assertFalse(self.lock.exists())
        def lost(session, command, **fields):
            if command == 'end_activity':
                raise applepie.LeaseError('lost journal reply')
            return self.reply(session, command, **fields)
        self.request.reset_mock()
        self.request.side_effect = lost
        with redirect_stderr(io.StringIO()), self.assertRaisesRegex(applepie.LeaseError, 'outcome not confirmed'):
            self.load()
        self.process.assert_called_once()
        self.child.stdout.close.assert_called_once()
        self.assertNotIn('finish_operation', [c.args[1] for c in self.request.call_args_list])
        self.assertTrue(self.lock.exists())

    def test_programming_without_done_is_uncertain(self):
        self.checkout()
        self.process.side_effect = None
        with self.assertRaisesRegex(applepie.LeaseError, 'verification'):
            self.load()
        end = next(c.kwargs for c in self.request.call_args_list if c.args[1] == 'end_activity')
        self.assertEqual(end['outcome'], 'uncertain')
        self.assertFalse(self.lock.exists())

    def test_abandoned_compatibility_lock_expires(self):
        self.checkout()
        self.lock.mkdir(parents=True)
        owner = self.lock / 'owner.txt'
        owner.write_text(json.dumps({'pid': 99999999}))
        with applepie.reserve_board():
            self.assertEqual(json.loads(owner.read_text())['pid'], os.getpid())
        self.assertFalse(self.lock.exists())

    def test_compatibility_lock_timeout_and_live_owner(self):
        self.checkout()
        self.lock.mkdir(parents=True)
        owner = self.lock / 'owner.txt'
        owner.write_text(json.dumps({'pid': os.getpid()}))
        with self.assertRaisesRegex(applepie.LeaseError, 'reserved'):
            with applepie.reserve_board(): pass
        old = time.time() - applepie.STALE_GRACE_SECONDS - 1
        os.utime(owner, (old, old))
        with applepie.reserve_board():
            self.assertEqual(json.loads(owner.read_text())['pid'], os.getpid())
        self.assertFalse(self.lock.exists())

    def test_operation_admission_carries_executor_pid(self):
        self.checkout()
        with applepie.operation(): pass
        begin = next(c for c in self.request.call_args_list if c.args[1] == 'begin_operation')
        self.assertEqual(begin.kwargs['pid'], os.getpid())

    def test_checkout_is_private_and_session_scoped(self):
        path = self.checkout()
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
        self.assertEqual(json.loads(path.read_text())['lease_token'], self.lease)
        with patch.dict('os.environ', PGC_SESSION_ID='other-session'):
            with self.assertRaisesRegex(applepie.LeaseError, 'check out'):
                self.load()
        state = json.loads(path.read_text())
        path.write_text(json.dumps(dict(state, session='other-session')))
        with self.assertRaisesRegex(applepie.LeaseError, 'different session'):
            self.load()
        self.process.assert_not_called()

    def test_missing_lease_and_denials_never_spawn_programmer(self):
        with self.assertRaisesRegex(applepie.LeaseError, 'check out'):
            self.load()
        self.request.assert_not_called()
        self.checkout()
        for code in ('unauthorized', 'stale_lease', 'lease_yielding'):
            with self.subTest(code=code):
                self.request.side_effect = applepie.Denied(code)
                with self.assertRaisesRegex(applepie.LeaseError, code):
                    self.load()
                self.assertFalse(self.lock.exists())
        self.process.assert_not_called()

    def test_cli_reports_admission_denial_as_command_error(self):
        error = io.StringIO()
        with (patch('sys.argv', ['fpga', 'load', str(self.bitstream)]),
              patch.object(fpgatool, 'require_bitstream', return_value=self.bitstream),
              redirect_stdout(io.StringIO()), redirect_stderr(error)):
            self.assertEqual(fpgatool.main(), 1)
        self.assertIn('check out an APPLEPIE lease', error.getvalue())
        self.process.assert_not_called()

    def test_unavailable_socket_never_spawns_programmer(self):
        self.checkout()
        self.request.side_effect = applepie.Unavailable('APPLEPIE unavailable')
        with self.assertRaisesRegex(applepie.LeaseError, 'unavailable'):
            self.load()
        self.assertFalse(self.lock.exists())
        self.process.assert_not_called()

    def test_board_camera_uses_same_checkout_and_lock_after_programmer(self):
        self.checkout()
        commands = []

        def broker(session, command, **fields):
            self.assertTrue(self.lock.is_dir())
            commands.append(command)
            if command == 'capture':
                self.assertEqual(fields, dict(lease_token=self.lease, timeout=22, camera='board'))
                self.assertIsNone(applepie._ACTIVE.get())
                return {'camera': 'board'}
            return self.reply(session, command, **fields)

        self.request.side_effect = broker
        with applepie.reserve_board():
            self.load()
            self.assertEqual(applepie.capture_board(applepie.time.monotonic()+30), {'camera': 'board'})
            self.assertTrue(self.lock.is_dir())
        self.assertEqual(commands, ['begin_operation', 'begin_activity', 'end_activity', 'finish_operation', 'capture'])
        self.assertFalse(self.lock.exists())

    def test_ambiguous_camera_reply_keeps_lock_and_prevents_more_hardware(self):
        self.checkout()
        self.request.side_effect = applepie.LeaseError('capture transport interrupted')
        with redirect_stderr(io.StringIO()), applepie.reserve_board():
            with self.assertRaisesRegex(applepie.LeaseError, 'transport interrupted'):
                applepie.capture_board(applepie.time.monotonic()+30)
            with self.assertRaisesRegex(applepie.LeaseError, 'unresolved'):
                self.load()
        self.assertTrue(self.lock.is_dir())
        self.process.assert_not_called()

    def test_handoff_waits_for_child_close_and_prevents_next_operation(self):
        draining = False
        finished = False

        def communicate(*args, **kwargs):
            nonlocal draining
            draining = True
            self.assertGreater(kwargs['timeout'], 0)
            self.assertTrue(self.lock.is_dir())
            self.assertFalse(finished)
            return None, None

        def broker(session, command, **fields):
            nonlocal finished
            if command == 'begin_operation' and draining:
                raise applepie.Denied('lease_yielding')
            if command == 'finish_operation':
                self.child.stdout.close.assert_called_once()
                self.child.stderr.close.assert_called_once()
                self.assertTrue(self.lock.is_dir())
                finished = True
            return self.reply(session, command, **fields)

        self.checkout()
        self.request.side_effect = broker
        self.child.communicate.side_effect = communicate
        self.load()
        self.assertTrue(finished)
        self.assertFalse(self.lock.exists())
        with self.assertRaisesRegex(applepie.LeaseError, 'lease_yielding'):
            self.load()
        self.process.assert_called_once()

    def test_nonzero_programmer_finishes_after_reaping_and_propagates_failure(self):
        self.checkout()
        self.child.returncode = 1

        def broker(session, command, **fields):
            if command == 'finish_operation':
                self.child.communicate.assert_called_once()
                self.child.stdout.close.assert_called_once()
                self.child.stderr.close.assert_called_once()
            return self.reply(session, command, **fields)

        self.request.side_effect = broker
        with self.assertRaisesRegex(fpgatool.FPGAToolError, 'load failed'):
            self.load()
        self.assertEqual(self.request.call_args.args[1], 'finish_operation')
        self.assertFalse(self.lock.exists())

    def test_write_at_work_cutoff_releases_device_before_finishing(self):
        self.checkout()
        clock = [0]
        status = READY
        commands = []
        mailbox = Mailbox()
        engine = Mock()
        mailbox.bits = lambda value, length: value

        def send(word):
            nonlocal status
            command = word & 0xffffffff
            commands.append(command)
            status = GRANTED | BUSY if command == BEGIN else READY

        def broker(session, command, **fields):
            if command == 'finish_operation':
                self.assertEqual(status, READY)
                engine.close.assert_called_once_with(freeze=True)
            return self.reply(session, command, **fields)

        engine.read_dr.side_effect = lambda length: (status << 32) | MAGIC
        engine.write_dr.side_effect = send
        self.request.side_effect = broker

        def program(port):
            self.assertEqual(status, GRANTED | BUSY)
            clock[0] = 165  # Work cutoff for the 180-second admission.

        self.bitstream.write_bytes(b'content')
        with patch.object(mailbox, '_open', side_effect=lambda: setattr(mailbox, 'engine', engine)), patch('applepie.time.monotonic', side_effect=lambda: clock[0]):
            with self.assertRaisesRegex(applepie.LeaseError, 'deadline exhausted'):
                program_live_data(self.bitstream, program, reload=True,
                                  mailbox_factory=lambda _: mailbox,
                                  relay_factory=lambda _: nullcontext(Mock(port=10000)))
        self.assertEqual(commands, [BEGIN, RELEASE])
        self.assertEqual(self.request.call_args.args[1], 'finish_operation')
        self.assertFalse(self.lock.exists())

    def check_flash_cleanup(self, *, confirms_idle, xvc=False):
        self.checkout()
        clock = [0.0]
        status = READY
        commands = []
        polls = []
        relay_closed = not xvc
        mailbox = Mailbox()
        engine = Mock()
        mailbox.bits = lambda value, length: value

        def mailbox_send(word):
            nonlocal status
            command = word & 0xffffffff
            if command == RELEASE:
                self.assertEqual(polls, ['busy', 'idle'])
            commands.append(command)
            status = GRANTED | BUSY if command == BEGIN else READY

        def spi_exchange(bits):
            tx = bits.tobytes(msb=True, msby=False)
            opcode = tx[0]
            reply = bytes(12)
            if opcode == 0xd8:
                clock[0] = 165.0  # The erase reached the chip at the work cutoff.
            elif opcode == 0x05 and len(tx) == 3 and clock[0] >= 165.0:
                self.assertTrue(relay_closed)
                if polls and confirms_idle:
                    polls.append('idle')
                else:
                    polls.append('busy')
                    clock[0] += 8.0
                    reply = b'\0\0\x80'
            return Mock(**{'tobytes.return_value': reply})

        relay = Mock()
        relay.__enter__ = Mock(return_value=Mock(port=10000))

        def close_relay(*args):
            nonlocal relay_closed
            relay_closed = True

        relay.__exit__ = Mock(side_effect=close_relay)

        def program(port):
            applepie.mark_uncertain()
            clock[0] = 165.0
            raise subprocess.TimeoutExpired('loader', 1)

        self.bitstream.write_bytes(b'data')
        engine.read_dr.side_effect = lambda length: (status << 32) | MAGIC
        engine.write_dr.side_effect = mailbox_send
        engine.shift_and_update_register.side_effect = spi_exchange
        with (patch.object(mailbox, '_open', side_effect=lambda: setattr(mailbox, 'engine', engine)),
              patch('applepie.time.monotonic', side_effect=lambda: clock[0]),
              patch('programming.mini_filesystem.time.sleep'),
              redirect_stderr(io.StringIO())):
            if xvc:
                with self.assertRaises(subprocess.TimeoutExpired):
                    program_live_data(self.bitstream, program, mailbox_factory=lambda _: mailbox,
                                      relay_factory=lambda _: relay)
            else:
                with self.assertRaisesRegex(applepie.LeaseError, 'deadline exhausted'):
                    with mailbox, flash_grant(mailbox):
                        JtagSpiFlash(mailbox.engine).erase_sector(0, 0x10000)

        self.assertEqual(polls, ['busy', 'idle'] if confirms_idle else ['busy', 'busy'])
        self.assertEqual(commands, [BEGIN, RELEASE] if confirms_idle else [BEGIN])
        finished = confirms_idle and not xvc
        self.assertEqual(self.request.call_args.args[1],
                         'finish_operation' if finished else 'begin_operation')
        self.assertEqual(self.lock.exists(), not finished)

    def test_erase_at_cutoff_drains_chip_before_releasing_mailbox(self):
        self.check_flash_cleanup(confirms_idle=True)

    def test_erase_at_cutoff_with_unknown_chip_state_retains_grant(self):
        self.check_flash_cleanup(confirms_idle=False)

    def test_interrupted_xvc_drains_chip_after_relay_closes(self):
        self.check_flash_cleanup(confirms_idle=True, xvc=True)

    def test_interrupted_xvc_retains_grant_if_chip_idle_is_unknown(self):
        self.check_flash_cleanup(confirms_idle=False, xvc=True)

    def test_caught_cleanup_failure_blocks_next_programmer(self):
        self.checkout()
        with (patch.object(Mailbox, '_open'),
              patch.object(Mailbox, '_close', side_effect=OSError('USB close failed')),
              redirect_stderr(io.StringIO())):
            with self.assertRaisesRegex(applepie.LeaseError, 'cleanup could not be confirmed'):
                with applepie.operation():
                    with self.assertRaisesRegex(OSError, 'USB close failed'):
                        with Mailbox():
                            pass
                    with self.assertRaisesRegex(applepie.LeaseError, 'cleanup could not be confirmed'):
                        self.load()
        self.process.assert_not_called()
        self.assertTrue(self.lock.exists())
        self.assertEqual(self.request.call_args.args[1], 'begin_operation')

    def test_lost_completion_is_reported_inside_unrelated_exception_handler(self):
        self.checkout()

        def broker(session, command, **fields):
            if command == 'finish_operation':
                raise applepie.LeaseError('lost reply')
            return self.reply(session, command, **fields)

        self.request.side_effect = broker
        try:
            raise ValueError('unrelated caller error')
        except ValueError:
            with redirect_stderr(io.StringIO()), self.assertRaisesRegex(applepie.LeaseError, 'lost reply'):
                with applepie.operation():
                    pass
        self.assertTrue(self.lock.exists())

    def test_mailbox_reentry_preserves_original_handle_until_finish(self):
        self.checkout()
        mailbox = Mailbox()
        engine = Mock()

        def open_engine():
            mailbox.engine = engine

        def broker(session, command, **fields):
            if command == 'finish_operation':
                engine.close.assert_called_once_with(freeze=True)
            return self.reply(session, command, **fields)

        self.request.side_effect = broker
        with patch.object(mailbox, '_open', side_effect=open_engine) as opened:
            with mailbox:
                with self.assertRaisesRegex(fpgatool.FPGAToolError, 'already open'):
                    with mailbox:
                        self.fail('opened the same mailbox twice')
                self.assertIs(mailbox.engine, engine)
                engine.close.assert_not_called()
            opened.assert_called_once()
        self.assertEqual(self.request.call_args.args[1], 'finish_operation')
        self.assertIsNone(mailbox._connection)
        self.assertFalse(self.lock.exists())

    def test_mailbox_can_be_reused_after_failed_entry(self):
        self.checkout()
        mailbox = Mailbox()
        with (patch.object(mailbox, '_open', side_effect=[OSError('open failed'), None]),
              patch.object(mailbox, '_close') as close):
            with self.assertRaisesRegex(OSError, 'open failed'):
                with mailbox:
                    pass
            self.assertIsNone(mailbox._connection)
            with mailbox:
                pass
        close.assert_called_once()
        self.assertIsNone(mailbox._connection)
        self.assertFalse(self.lock.exists())

    def test_mailbox_interruption_immediately_after_open_still_closes(self):
        self.checkout()
        mailbox = Mailbox()
        engine = Mock()
        connecting = Mailbox._connected.__wrapped__.__code__

        def interrupt_after_open(frame, event, value):
            if (event == 'line' and frame.f_code is connecting and
                    getattr(mailbox, 'engine', None) is engine):
                raise KeyboardInterrupt
            return interrupt_after_open

        def broker(session, command, **fields):
            if command == 'finish_operation':
                engine.close.assert_called_once_with(freeze=True)
            return self.reply(session, command, **fields)

        self.request.side_effect = broker
        previous_trace = sys.gettrace()
        with patch.object(mailbox, '_open', side_effect=lambda: setattr(mailbox, 'engine', engine)):
            try:
                sys.settrace(interrupt_after_open)
                with self.assertRaises(KeyboardInterrupt):
                    with mailbox:
                        self.fail('interrupted entry must not reach the body')
            finally:
                sys.settrace(previous_trace)
        self.assertEqual(self.request.call_args.args[1], 'finish_operation')
        self.assertFalse(self.lock.exists())

    def test_interrupted_mailbox_entry_holds_admission_if_close_fails(self):
        self.checkout()
        mailbox = Mailbox()
        engine = Mock()
        engine.close.side_effect = OSError('unconfirmed USB close')

        def open_engine():
            mailbox.engine = engine
            raise KeyboardInterrupt

        with patch.object(mailbox, '_open', side_effect=open_engine), redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(OSError, 'unconfirmed USB close'):
                with mailbox:
                    self.fail('interrupted entry must not reach the body')
        engine.close.assert_called_once_with(freeze=True)
        self.assertEqual(self.request.call_args.args[1], 'begin_operation')
        self.assertTrue(self.lock.exists())

    def test_interrupted_pending_flash_check_retains_admission(self):
        self.checkout()
        engine = Mock()

        class InterruptedMailbox(Mailbox):
            def __getattribute__(self, name):
                if name == '_flash_command' and engine.close.called:
                    raise KeyboardInterrupt
                return super().__getattribute__(name)

        mailbox = InterruptedMailbox()
        mailbox.bits = lambda value, length: value
        with (patch.object(mailbox, '_open', side_effect=lambda: setattr(mailbox, 'engine', engine)),
              redirect_stderr(io.StringIO())):
            with self.assertRaises(KeyboardInterrupt):
                with mailbox:
                    mailbox.send(BEGIN)

        engine.write_dr.assert_called_once_with((MAGIC << 32) | BEGIN)
        engine.close.assert_called_once_with(freeze=True)
        self.assertNotIn('finish_operation', [c.args[1] for c in self.request.call_args_list])
        self.assertTrue(self.lock.is_dir())

    def test_unconfirmed_mailbox_close_does_not_finish_admission(self):
        self.checkout()
        with (patch.object(Mailbox, '_open'),
              patch.object(Mailbox, '_close', side_effect=OSError('USB close failed')),
              redirect_stderr(io.StringIO())):
            with self.assertRaisesRegex(OSError, 'USB close failed'):
                with Mailbox():
                    pass
        self.assertNotIn('finish_operation', [c.args[1] for c in self.request.call_args_list])
        self.assertTrue(self.lock.exists())

    def test_finish_follows_mailbox_close_and_lost_completion_keeps_interlock(self):
        self.checkout()
        close = Mock()

        def broker(session, command, **fields):
            if command == 'finish_operation':
                close.assert_called_once()
                raise applepie.LeaseError('lost reply')
            return self.reply(session, command, **fields)

        self.request.side_effect = broker
        with patch.object(Mailbox, '_open'), patch.object(Mailbox, '_close', close):
            with redirect_stderr(io.StringIO()), self.assertRaisesRegex(applepie.LeaseError, 'lost reply'):
                with Mailbox():
                    close.assert_not_called()
        self.assertTrue(self.lock.exists())
        with self.assertRaisesRegex(applepie.LeaseError, 'reserved'):
            self.load()
        self.process.assert_not_called()

    def test_qualification_excludes_legacy_lock_across_worktrees(self):
        self.checkout()
        self.lock.mkdir(parents=True)
        owner = self.lock / 'owner.txt'
        owner.write_text('unfamiliar stale lock')
        with self.assertRaisesRegex(QualificationError, 'reserved'):
            with board_lease(Path('/other/worktree'), {'seconds': 2}):
                self.fail('legacy lock bypassed')
        self.assertEqual(owner.read_text(), 'unfamiliar stale lock')
        owner.unlink()
        self.lock.rmdir()
        with board_lease(Path('/other/worktree'), {'seconds': 2}):
            self.load()
        self.assertFalse(self.lock.exists())
        self.assertEqual([c.args[1] for c in self.request.call_args_list],
                         ['status', 'checkout', 'begin_operation', 'begin_activity', 'end_activity', 'finish_operation'])

    def test_check_in_and_queue_cancel_clear_private_state(self):
        path = self.checkout()
        with redirect_stdout(io.StringIO()):
            applepie.lease_command(Namespace(action='check-in'))
        self.assertEqual(json.loads(path.read_text()), dict(session='test-session'))
        ticket = str(uuid4())

        def broker(session, command, **fields):
            if command == 'checkout':
                return dict(ticket=ticket)
            if command == 'cancel':
                self.assertEqual(fields, dict(ticket=ticket))
                return {}
            return self.reply(session, command, **fields)

        self.request.side_effect = broker
        output = io.StringIO()
        with redirect_stdout(output):
            applepie.lease_command(Namespace(action='checkout', thread_id='test-thread',
                                            display_name='Test thread'))
            applepie.lease_command(Namespace(action='cancel'))
        self.assertNotIn(ticket, output.getvalue())
        self.assertEqual(json.loads(path.read_text()), dict(session='test-session'))

    def test_expired_credentials_can_be_replaced_by_a_new_thread_in_same_epoch(self):
        for action, field, code in (('check-in', 'lease_token', 'stale_lease'),
                                    ('cancel', 'ticket', 'stale_ticket')):
            with self.subTest(action=action):
                def broker(session, command, **fields):
                    if command == 'status':
                        return {'lease_status': {'checkout_epoch': self.epoch}}
                    if command == 'checkout':
                        return {field: self.lease}
                    raise applepie.Denied(code)

                self.request.side_effect = broker
                with redirect_stdout(io.StringIO()):
                    applepie.lease_command(Namespace(action='checkout', thread_id='old-thread',
                                                    display_name='Old thread'))
                path = next((self.app / 'fpga-sessions').glob('*.json'))
                old = path.read_bytes()
                with patch('applepie.request', side_effect=applepie.LeaseError('lost reply')):
                    with self.assertRaisesRegex(applepie.LeaseError, 'lost reply'):
                        applepie.lease_command(Namespace(action=action))
                self.assertEqual(path.read_bytes(), old)
                with self.assertRaisesRegex(applepie.Denied, code):
                    applepie.lease_command(Namespace(action=action))
                with redirect_stdout(io.StringIO()):
                    applepie.lease_command(Namespace(action='checkout', thread_id='new-thread',
                                                    display_name='New thread'))
                state = json.loads(path.read_text())
                self.assertEqual(state['thread_id'], 'new-thread')
                self.assertEqual(state['checkout_epoch'], self.epoch)
                self.assertNotEqual(state['checkout_id'], json.loads(old)['checkout_id'])
                path.unlink()

    def test_uart_stimulus_denied_before_port_open(self):
        self.checkout()
        self.request.side_effect = applepie.Denied('lease_yielding')
        with patch.object(applepie, '_open_fd') as opened:
            with self.assertRaisesRegex(applepie.Denied, 'lease_yielding'):
                send_uart.send('/dev/mock', b'ABC')
        opened.assert_not_called()
        self.process.assert_not_called()
        self.assertFalse(self.lock.exists())

    def test_uart_stimulus_reaps_drain_worker_and_closes_before_finish(self):
        self.checkout()
        self.child.pid = 5000

        def broker(session, command, **fields):
            if command == 'finish_operation':
                self.child.communicate.assert_called_once()
                closed.assert_called_once_with(42)
            return self.reply(session, command, **fields)

        self.request.side_effect = broker
        attributes = [0, 0, 0, 0, 0, 0, [0] * send_uart.termios.NCCS]
        with (patch.object(send_uart.termios, 'tcgetattr', return_value=attributes),
              patch.object(send_uart.termios, 'tcsetattr'),
              patch.object(applepie, '_open_fd', return_value=42),
              patch.object(applepie, '_close_fd') as closed):
            send_uart.send('/dev/mock', b'ABC', delay_ms=10)

        self.assertEqual(self.process.call_args.kwargs['pass_fds'], (42,))
        self.assertEqual(self.child.communicate.call_args.kwargs['input'], b'ABC')
        self.assertGreater(self.child.communicate.call_args.kwargs['timeout'], 0)
        self.assertEqual(self.request.call_args.args[1], 'finish_operation')
        self.assertFalse(self.lock.exists())

    def test_interrupted_uart_open_retains_admission(self):
        self.checkout()
        with (patch.object(applepie, '_open_fd', side_effect=KeyboardInterrupt) as opened,
              patch.object(applepie, '_close_fd') as closed,
              redirect_stderr(io.StringIO())):
            with self.assertRaises(KeyboardInterrupt):
                send_uart.send('/dev/mock', b'ABC')
        opened.assert_called_once()
        closed.assert_not_called()
        self.process.assert_not_called()
        self.assertEqual(self.request.call_args.args[1], 'begin_operation')
        self.assertTrue(self.lock.is_dir())

    def test_uart_reservation_survives_interruption_before_caller_cleanup(self):
        self.checkout()
        with patch.object(applepie, '_open_fd', return_value=42), redirect_stderr(io.StringIO()):
            with self.assertRaises(KeyboardInterrupt):
                with applepie.operation():
                    applepie.open_uart('/dev/mock')
                    raise KeyboardInterrupt
        self.assertEqual(self.request.call_args.args[1], 'begin_operation')
        self.assertTrue(self.lock.is_dir())

    def test_definitive_uart_open_failure_releases_admission(self):
        self.checkout()
        with patch.object(applepie, '_open_fd', side_effect=FileNotFoundError('port absent')):
            with self.assertRaisesRegex(FileNotFoundError, 'port absent'):
                send_uart.send('/dev/mock', b'ABC')
        self.assertEqual(self.request.call_args.args[1], 'finish_operation')
        self.assertFalse(self.lock.exists())

    def test_interrupted_programmer_launch_retains_admission(self):
        self.checkout()
        self.process.side_effect = KeyboardInterrupt
        with redirect_stderr(io.StringIO()), self.assertRaises(KeyboardInterrupt):
            applepie.run_hardware(['loader'])
        self.process.assert_called_once()
        self.child.communicate.assert_not_called()
        self.assertEqual(self.request.call_args.args[1], 'begin_operation')
        self.assertTrue(self.lock.is_dir())

    def test_definitive_exec_failure_releases_admission(self):
        self.checkout()
        self.process.side_effect = FileNotFoundError('no programmer')
        with self.assertRaisesRegex(FileNotFoundError, 'no programmer'):
            applepie.run_hardware(['missing-loader'])
        self.child.communicate.assert_not_called()
        self.assertEqual(self.request.call_args.args[1], 'finish_operation')
        self.assertFalse(self.lock.exists())

    def test_signal_terminated_programmer_retains_admission(self):
        self.child.returncode = -signal.SIGKILL
        for check in (True, False):
            with self.subTest(check=check), redirect_stderr(io.StringIO()):
                self.checkout()
                error = subprocess.CalledProcessError if check else applepie.LeaseError
                with self.assertRaises(error) as exc:
                    applepie.run_hardware(['loader'], check=check)
                if check:
                    self.assertEqual(exc.exception.returncode, -signal.SIGKILL)
                else:
                    self.assertIn('cleanup could not be confirmed', str(exc.exception))
                self.assertEqual(self.request.call_args.args[1], 'begin_operation')
                self.assertTrue(self.lock.is_dir())
                # This is a simulated incident in the test's temporary directory.
                (self.lock / 'owner.txt').unlink()
                self.lock.rmdir()

    def test_timeout_kills_and_reaps_before_returning_unresolved(self):
        self.checkout()
        self.child.pid = 4242
        self.child.communicate.side_effect = subprocess.TimeoutExpired('loader', 1)
        with redirect_stderr(io.StringIO()), self.assertRaises(subprocess.TimeoutExpired):
            self.load()
        applepie.os.killpg.assert_called_once_with(4242, signal.SIGKILL)
        self.child.wait.assert_called_once_with(timeout=5)
        self.child.stdout.close.assert_called_once()
        self.assertTrue(self.lock.is_dir())
        self.assertNotIn('finish_operation', [c.args[1] for c in self.request.call_args_list])

    def test_wire_uses_version_and_never_displays_error_payload(self):
        # Exercise the transport saved on the class before setUp installs the broker mock.
        fake = Mock(spec=socket.socket)
        fake.__enter__ = Mock(return_value=fake)
        fake.__exit__ = Mock(return_value=False)
        fake.recv.return_value = json.dumps(dict(ok=False, version=1, code='stale_lease',
                                                  error=self.lease)).encode() + b'\n'
        with patch('applepie.socket.socket', return_value=fake), patch('applepie.private'):
            with self.assertRaisesRegex(applepie.Denied, r'\(stale_lease\)\Z') as error:
                type(self).wire('test-session', 'check_in', lease_token=self.lease)
        self.assertNotIn(self.lease, str(error.exception))
        self.assertEqual(json.loads(fake.sendall.call_args.args[0]),
                         dict(version=1, client_id='test-session', command='check_in',
                              lease_token=self.lease))

    wire = staticmethod(applepie.request)
