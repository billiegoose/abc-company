from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from uuid import uuid4

from lab_broker.broker import Broker
from lab_broker.storage import Store
from lab_broker.process import Process, client_id


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = Store(self.root)
        self.clock = 1000.0
        self.wall = 2000000000.0
        self.dead = set()
        self.start()
        self.call('authorize', admin_token=self.store.admin)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def start(self, boot='test-boot'):
        self.broker = Broker(self.store, now=lambda: self.clock,
                             wall=lambda: self.wall, exited=lambda pid: pid in self.dead, boot=boot)

    def call(self, command, **fields):
        return self.broker.handle(dict(version=1, command=command, **fields))

    def checkout(self, client='build', **fields):
        return dict(client_id=client, display_name=client + ' executor',
                    checkout_id=str(uuid4()), checkout_epoch=self.broker.state['epoch'], **fields)

    def owner(self):
        checkout = self.checkout()
        reply = self.call('checkout', **checkout)
        self.assertTrue(reply['ok'], reply)
        return dict(client_id=checkout['client_id'], lease_token=reply['lease_token'])

    def begin(self, owner, sequence=1, budget=60, **fields):
        return self.call('begin_operation', **owner, sequence=sequence, budget_seconds=budget, **fields)

    def kinds(self):
        return [e['event'] for e in self.store.history()]

    def test_native_identity_uses_existing_queue_and_admission(self):
        meta = dict(thread_id='thread:delegated%3Atask', display_name='Native fixture',
                    provider='codex', environment_id='environment')
        client = 't3-codex:' + hashlib.sha256(b'environment\0thread:delegated%3Atask').hexdigest()
        native = self.checkout(client, t3=meta)
        pgc = self.owner()
        self.assertEqual(self.call('checkout', **dict(native, client_id='wrong'))['code'], 'invalid_request')
        self.assertEqual(self.call('checkout', **dict(native, t3=dict(meta, thread_id='other')))['code'], 'invalid_request')
        ticket = self.call('checkout', **native)['ticket']
        self.assertTrue(self.call('check_in', **pgc)['ok'])
        native_lease = self.call('checkout', **native, ticket=ticket)['lease_token']
        native_owner = dict(client_id=client, lease_token=native_lease)
        self.assertEqual(self.call('begin_capture', client_id='other', lease_token=native_lease)['code'], 'stale_lease')
        work = self.begin(native_owner)
        self.assertTrue(work['ok'])
        self.assertEqual(self.call('begin_capture', **native_owner)['code'], 'operation_in_progress')
        self.assertTrue(self.call('finish_operation', **native_owner, operation_token=work['operation_token'])['ok'])
        photo = self.call('begin_capture', **native_owner)
        self.assertEqual(photo['client']['t3'], meta)
        self.call('revoke', admin_token=self.store.admin)
        self.assertFalse(self.begin(native_owner, sequence=2)['ok'])
        self.assertTrue(self.call('finish_operation', **native_owner, operation_token=photo['operation_token'])['ok'])
        self.assertIsNone(self.call('status')['owner'])
        events = self.store.history()
        self.assertTrue(any(e.get('client', {}) and e['client'].get('t3') == meta for e in events))
        serialized = json.dumps(events)
        for secret in (native_lease, ticket, work['operation_token'], photo['operation_token'], native['checkout_id']):
            self.assertNotIn(secret, serialized)

    def test_camera_and_fpga_share_admission_without_sharing_sequence(self):
        owner = self.owner()
        self.assertEqual(self.call('begin_capture', client_id='other', lease_token=owner['lease_token'])['code'], 'stale_lease')
        fpga = self.begin(owner)
        self.assertEqual(self.call('begin_capture', **owner)['code'], 'operation_in_progress')
        self.assertTrue(self.call('finish_operation', **owner, operation_token=fpga['operation_token'])['ok'])
        camera = self.call('begin_capture', **owner)
        self.assertTrue(camera['ok'])
        self.assertEqual(camera['client']['client_id'], 'build')
        self.assertEqual(self.call('begin_capture', **owner)['code'], 'operation_in_progress')
        self.assertEqual(self.begin(owner, sequence=2)['code'], 'operation_in_progress')
        self.clock += 20
        status = self.call('status')
        self.assertTrue(status['recovery_required'])
        self.assertEqual(status['lease_age'], 20)
        self.assertTrue(self.call('finish_operation', **owner, operation_token=camera['operation_token'])['ok'])
        self.assertTrue(self.begin(owner, sequence=2)['ok'])

    def test_idle_authorization_exact_boundary_and_polling(self):
        self.clock += 3599.999
        self.assertTrue(self.call('status')['authorized'])
        self.wall -= 100000
        self.clock += .001
        self.assertFalse(self.call('status')['authorized'])
        self.call('authorize', admin_token=self.store.admin)
        owner = self.owner()
        self.clock += 10000
        self.assertTrue(self.call('status')['authorized'])
        self.call('check_in', **owner)
        self.clock += 3600
        self.assertFalse(self.call('status')['authorized'])

    def test_fifo_refresh_and_contested_tenure(self):
        owner = self.owner()
        self.clock += 580
        first, second = self.checkout('one'), self.checkout('two')
        ticket = self.call('checkout', **first)['ticket']
        self.call('checkout', **second)
        self.clock += 19.999
        self.assertEqual(self.call('status')['owner']['client_id'], 'build')
        self.assertTrue(self.call('refresh', client_id='one', ticket=ticket)['ok'])
        self.clock += .001
        self.assertIsNone(self.call('status')['owner'])
        self.assertIn('ticket', self.call('checkout', **second))
        lease = self.call('checkout', **first, ticket=ticket)['lease_token']
        self.assertEqual(self.call('status')['owner']['client_id'], 'one')
        self.assertEqual(self.begin(owner)['code'], 'stale_lease')
        self.assertTrue(self.call('check_in', client_id='one', lease_token=lease)['ok'])
        self.assertIn('lease_token', self.call('checkout', **second))

    def test_ticket_expiry_exact_boundary_and_delayed_handoff(self):
        self.owner()
        self.clock += 590
        request = self.checkout('waiting')
        ticket = self.call('checkout', **request)['ticket']
        self.clock += 30
        self.assertEqual(self.call('refresh', client_id='waiting', ticket=ticket)['code'], 'stale_ticket')
        # Ticket was live at tenure end even though no request observed it then.
        self.assertIsNone(self.call('status')['owner'])
        self.assertEqual(self.call('checkout', **request)['code'], 'checkout_retired')
        self.clock += 3599.999
        self.assertTrue(self.call('status')['authorized'])
        self.clock += .001
        self.assertFalse(self.call('status')['authorized'])

    def test_ticket_expired_at_tenure_does_not_force_handoff(self):
        self.owner()
        self.clock += 570
        self.call('checkout', **self.checkout('waiter'))
        self.clock += 30
        self.assertIsNotNone(self.call('status')['owner'])

    def test_live_queue_keeps_authorization_and_idle_starts_at_last_expiry(self):
        owner = self.owner()
        ticket = self.call('checkout', **self.checkout('waiting'))['ticket']
        self.call('check_in', **owner)
        for _ in range(145):
            self.clock += 25
            self.assertTrue(self.call('refresh', client_id='waiting', ticket=ticket)['ok'])
        self.assertTrue(self.call('status')['authorized'])
        self.clock += 30 + 3599.999
        self.assertTrue(self.call('status')['authorized'])
        self.clock += .001
        self.assertFalse(self.call('status')['authorized'])

    def test_active_operation_drains_on_tenure_checkin_and_revocation(self):
        for transition in ('tenure', 'check_in', 'revoke'):
            with self.subTest(transition=transition):
                if self.broker.state['owner']:
                    self.call('check_in', client_id='build', lease_token=self.broker.state['owner']['token'])
                self.call('authorize', admin_token=self.store.admin)
                owner = self.owner()
                op = self.begin(owner, budget=3600)
                self.assertTrue(op['ok'])
                if transition == 'tenure':
                    self.clock += 601
                    self.call('checkout', **self.checkout('waiting'))
                elif transition == 'check_in':
                    self.call('check_in', **owner)
                else:
                    self.call('revoke', admin_token=self.store.admin)
                status = self.call('status')
                self.assertTrue(status['draining'])
                self.assertTrue(status['operation_unresolved'])
                self.assertFalse(self.begin(owner, sequence=2)['ok'])
                self.assertTrue(self.call('finish_operation', **owner, operation_token=op['operation_token'])['ok'])
                self.assertIsNone(self.call('status')['owner'])
                self.clock += 31
                self.call('status')

    def test_lost_replies_retry_dedup_and_sequence_replay(self):
        checkout = self.checkout(t3={'thread_id': 'optional', 'display_name': 'Optional thread'})
        one = self.call('checkout', **checkout)
        self.assertEqual(one, self.call('checkout', **checkout))
        owner = dict(client_id='build', lease_token=one['lease_token'])
        op = self.begin(owner)
        self.assertEqual(op, self.begin(owner))
        self.assertEqual(self.begin(owner, budget=61)['code'], 'invalid_sequence')
        self.assertEqual(self.begin(owner, sequence=2)['code'], 'operation_in_progress')
        finish = dict(**owner, operation_token=op['operation_token'])
        self.assertTrue(self.call('finish_operation', **finish)['ok'])
        self.assertTrue(self.call('finish_operation', **finish)['ok'])
        self.assertEqual(self.begin(owner)['code'], 'invalid_sequence')
        self.assertTrue(self.begin(owner, sequence=2)['ok'])
        self.assertTrue(self.call('finish_operation', **finish)['ok'])
        self.assertEqual(self.kinds().count('checked_out'), 1)
        self.assertEqual(self.kinds().count('operation_admitted'), 2)
        self.assertEqual(self.kinds().count('operation_finished'), 1)
        serialized = json.dumps(self.store.history())
        for secret in (self.store.admin, one['lease_token'], op['operation_token']):
            self.assertNotIn(secret, serialized)
        events = self.store.history()
        self.assertEqual(len({e['event_id'] for e in events}), len(events))
        self.assertTrue(all(e['timestamp'] and e['resource'] for e in events))

    def test_checkin_and_cancel_lost_replies(self):
        owner = self.owner()
        queued = self.checkout('waiting')
        ticket = self.call('checkout', **queued)['ticket']
        for _ in range(2):
            self.assertTrue(self.call('cancel', client_id='waiting', ticket=ticket)['ok'])
            self.assertTrue(self.call('check_in', **owner)['ok'])
        self.assertEqual(self.call('checkout', **queued)['code'], 'checkout_retired')
        self.assertEqual(self.kinds().count('released'), 1)
        self.assertEqual(self.kinds().count('ticket_cancelled'), 1)

    def test_overdue_not_release_until_grace_exact_boundary(self):
        owner = self.owner()
        op = self.begin(owner, budget=1)
        self.clock += 1
        overdue = self.begin(owner, budget=1)
        self.assertEqual(overdue['code'], 'operation_overdue')
        self.assertEqual(overdue['operation_token'], op['operation_token'])
        self.clock += 1199.999
        self.assertTrue(self.call('status')['operation_unresolved'])
        self.clock += .001
        self.assertFalse(self.call('status')['operation_unresolved'])
        event = self.store.history()[1]  # release follows expiry
        self.assertEqual(event['event'], 'operation_expired')
        self.assertFalse(event['hardware_quiescence_verified'])
        self.assertEqual(self.begin(owner)['code'], 'stale_lease')

    def test_executor_exit_recovers_and_admission_rejects_dead_executor(self):
        owner = self.owner()
        self.dead.add(42)
        self.assertEqual(self.begin(owner, executor_pid=42)['code'], 'executor_exited')
        self.dead.clear()
        self.assertTrue(self.begin(owner, executor_pid=42)['ok'])
        self.dead.add(42)
        self.assertFalse(self.call('status')['operation_unresolved'])
        event = next(e for e in self.store.history() if e['event'] == 'operation_expired')
        self.assertEqual(event['reason'], 'executor_exit')

    def test_restart_interlock_epoch_and_history_survive(self):
        owner = self.owner()
        old_epoch = self.broker.state['epoch']
        self.begin(owner, budget=10)
        original_events = self.store.history()
        self.store.close()
        self.store = Store(self.root)
        self.start()
        self.assertNotEqual(old_epoch, self.broker.state['epoch'])
        self.assertFalse(self.call('status')['authorized'])
        self.assertTrue(self.call('status')['operation_unresolved'])
        self.assertEqual(self.begin(owner)['code'], 'stale_lease')
        self.call('authorize', admin_token=self.store.admin)
        self.assertEqual(self.call('checkout', **self.checkout())['code'], 'operation_unresolved')
        self.clock += 1209.999
        self.assertTrue(self.call('status')['operation_unresolved'])
        self.clock += .001
        self.assertFalse(self.call('status')['operation_unresolved'])
        self.assertIn('lease_token', self.call('checkout', **self.checkout()))
        persisted = self.store.history()
        self.assertTrue(all(event in persisted for event in original_events))

    def test_reboot_conservatively_rebases_monotonic_deadline(self):
        owner = self.owner()
        self.begin(owner, budget=10, executor_pid=42)
        self.clock = 1
        self.wall += 999999
        self.start(boot='different-boot')
        self.dead.add(42)  # Old PID belongs to another boot, so ignore it.
        self.clock += 1209.999
        self.assertTrue(self.call('status')['operation_unresolved'])
        self.clock += .001
        self.assertFalse(self.call('status')['operation_unresolved'])

    def test_invalid_credentials_epoch_sequences_and_budgets(self):
        self.assertEqual(self.call('revoke', admin_token='wrong')['code'], 'unauthorized_admin')
        checkout = self.checkout()
        checkout['checkout_epoch'] = str(uuid4())
        self.assertEqual(self.call('checkout', **checkout)['code'], 'stale_checkout_epoch')
        owner = self.owner()
        invalid = dict(owner, lease_token=str(uuid4()))
        self.assertEqual(self.begin(invalid)['code'], 'stale_lease')
        for seq in (0, -1, True, 2**63):
            self.assertEqual(self.begin(owner, sequence=seq)['code'], 'invalid_sequence')
        for budget in (0, 3601, True, float('inf')):
            self.assertEqual(self.begin(owner, budget=budget)['code'], 'invalid_budget')
        self.assertTrue(self.begin(owner, budget=3600)['ok'])
        for malformed in (None, [], {'version': 1, 'command': []},
                          {'version': True, 'command': 'status'},
                          {'version': 1, 'command': 'status', 'extra': 'rejected'}):
            self.assertEqual(self.broker.handle(malformed)['code'], 'invalid_request')

    def shell_fixture(self):
        shell = Process(100, 'darwin:123:456', 1, os.getuid(), 'zsh', True)
        command = Process(101, 'darwin:124:456', 100, os.getuid(), 'Python', True)
        live = {100: shell, 101: command}
        self.broker.inspect = live.get
        return shell, command, live

    def shell_checkout(self, shell, command=None):
        fields = {'shell': shell.ref}
        if command:
            fields['command_process'] = command.ref
        return self.checkout(client_id(command.ref if command else shell.ref, command=bool(command)), **fields)

    def test_shell_requires_separate_grant_and_valid_creation_identity(self):
        shell, command, live = self.shell_fixture()
        req = self.shell_checkout(shell)
        self.assertEqual(self.call('checkout', **req)['code'], 'shell_not_authorized')
        self.assertEqual(self.call('authorize_shell', shell=shell.ref, admin_token='bad')['code'], 'unauthorized_admin')
        self.assertTrue(self.call('authorize_shell', shell=shell.ref, admin_token=self.store.admin)['ok'])
        self.assertIn('lease_token', self.call('checkout', **req))
        live[100] = Process(100, 'darwin:999:1', 1, os.getuid(), 'zsh', True)
        status = self.call('status')
        self.assertIsNone(status['owner'])
        self.assertEqual(status['authorized_shells'], [])
        self.assertEqual(self.call('checkout', **self.shell_checkout(live[100]))['code'], 'shell_not_authorized')

    def test_shell_exit_drains_and_preserves_agent_fifo(self):
        shell, command, live = self.shell_fixture()
        self.call('authorize_shell', shell=shell.ref, admin_token=self.store.admin)
        req = self.shell_checkout(shell)
        lease = self.call('checkout', **req)['lease_token']
        owner = dict(client_id=req['client_id'], lease_token=lease)
        op = self.begin(owner, executor_pid=101)
        self.assertTrue(op['ok'])
        first, second = self.checkout('agent-one'), self.checkout('agent-two')
        self.assertIn('ticket', self.call('checkout', **first))
        self.assertIn('ticket', self.call('checkout', **second))
        del live[100]
        status = self.call('status')
        self.assertTrue(status['draining'])
        self.assertTrue(status['operation_unresolved'])
        self.assertFalse(self.begin(owner, executor_pid=101)['ok'])
        self.assertTrue(self.call('finish_operation', **owner, operation_token=op['operation_token'])['ok'])
        self.assertIsNone(self.call('status')['owner'])
        self.assertIn('ticket', self.call('checkout', **second))
        self.assertIn('lease_token', self.call('checkout', **first))

    def test_one_off_command_exit_and_dead_queue_cleanup(self):
        shell, command, live = self.shell_fixture()
        self.call('authorize_shell', shell=shell.ref, admin_token=self.store.admin)
        req = self.shell_checkout(shell, command)
        lease = self.call('checkout', **req)['lease_token']
        owner = dict(client_id=req['client_id'], lease_token=lease)
        self.assertFalse(self.begin(owner, executor_pid=102)['ok'])
        op = self.begin(owner, executor_pid=101)
        self.assertTrue(op['ok'])
        del live[101]
        self.assertTrue(self.call('status')['operation_unresolved'])
        self.dead.add(101)
        self.assertIsNone(self.call('status')['owner'])
        live[101] = command
        agent = self.owner()
        req = self.shell_checkout(shell, command)
        self.assertIn('ticket', self.call('checkout', **req))
        del live[101]
        self.assertEqual(self.call('status')['waiting'], [])
        self.call('check_in', **agent)
        self.assertIsNone(self.call('status')['owner'])

    def test_shell_grants_revoke_expire_and_fail_closed_on_unknown_process(self):
        shell, _, live = self.shell_fixture()
        self.call('authorize_shell', shell=shell.ref, admin_token=self.store.admin)
        req = self.shell_checkout(shell)
        lease = self.call('checkout', **req)['lease_token']
        owner = dict(client_id=req['client_id'], lease_token=lease)
        def unknown(pid):
            raise OSError('unknown')
        self.broker.inspect = unknown
        self.assertEqual(self.begin(owner)['code'], 'shell_not_authorized')
        self.assertIsNotNone(self.call('status')['owner'])
        self.broker.inspect = live.get
        self.call('revoke', admin_token=self.store.admin)
        self.call('authorize', admin_token=self.store.admin)
        self.assertEqual(self.call('checkout', **self.shell_checkout(shell))['code'], 'shell_not_authorized')
        self.call('authorize_shell', shell=shell.ref, admin_token=self.store.admin)
        self.clock += 3600
        self.assertFalse(self.call('status')['authorized'])
        self.assertEqual(self.call('status')['authorized_shells'], [])

    def test_transaction_failure_rolls_back_admission_and_journal(self):
        owner = self.owner()
        before, history = deepcopy(self.broker.state), self.store.history()
        self.store.db.execute("CREATE TRIGGER fail_admission BEFORE INSERT ON events WHEN json_extract(NEW.body, '$.event')='operation_admitted' BEGIN SELECT RAISE(ABORT, 'injected failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.begin(owner)
        self.assertEqual(self.broker.state, before)
        self.assertEqual(self.store.load(), before)
        self.assertEqual(self.store.history(), history)
        with self.assertRaises(RuntimeError):
            self.begin(owner)
        self.store.db.execute('DROP TRIGGER fail_admission')
        self.start()
        self.call('authorize', admin_token=self.store.admin)
        self.assertTrue(self.begin(self.owner())['ok'])

    def test_failed_completion_keeps_recovery_interlock(self):
        owner = self.owner()
        op = self.begin(owner)
        self.store.db.execute("CREATE TRIGGER fail_finish BEFORE INSERT ON events WHEN json_extract(NEW.body, '$.event')='operation_finished' BEGIN SELECT RAISE(ABORT, 'injected failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.call('finish_operation', **owner, operation_token=op['operation_token'])
        self.assertIsNotNone(self.store.load()['operation'])
        self.start()
        self.assertTrue(self.call('status')['operation_unresolved'])

    def test_commit_delay_cannot_return_unexpired_admission(self):
        owner = self.owner()
        save = self.store.save

        def delayed_save(state, events):
            save(state, events)
            self.clock += 60

        self.store.save = delayed_save
        reply = self.begin(owner)
        self.assertEqual(reply['code'], 'operation_overdue')
        self.assertIsNotNone(self.store.load()['operation'])

    def test_ambiguous_commit_poison_requires_reload(self):
        owner = self.owner()
        save = self.store.save

        def lost_commit_ack(state, events):
            save(state, events)
            raise OSError('commit acknowledgment lost')

        self.store.save = lost_commit_ack
        with self.assertRaises(OSError):
            self.begin(owner)
        with self.assertRaises(RuntimeError):
            self.begin(owner)
        self.store.save = save
        self.start()
        self.assertTrue(self.call('status')['operation_unresolved'])

    def test_journal_event_id_uniqueness_is_transactional(self):
        before = self.store.load()
        event = self.store.history()[0]
        changed = deepcopy(before)
        changed['authorized'] = False
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.save(changed, [event])
        self.assertEqual(self.store.load(), before)
        self.assertEqual(sum(e['event_id'] == event['event_id'] for e in self.store.history()), 1)


if __name__ == '__main__':
    unittest.main()
