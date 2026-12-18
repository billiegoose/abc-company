"""Counterexamples at the pinned source, using only disposable broker state."""
from pathlib import Path
import sys
import tempfile
import unittest
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'platform/lab_broker'))
from lab_broker.broker import Broker
from lab_broker.storage import Store


class AuditFixtures(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='anana130-audit-')
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name))
        self.addCleanup(self.store.close)
        self.clock = 0
        self.dead = False
        self.broker = Broker(self.store, now=lambda: self.clock, wall=lambda: 0,
                             exited=lambda pid: pid == 42 and self.dead, boot='fixture')
        self.call('authorize', admin_token=self.store.admin)

    def call(self, command, **fields):
        return self.broker.handle(dict(version=1, command=command, **fields))

    def checkout(self, client):
        reply = self.call('checkout', client_id=client, display_name=client,
                          checkout_id=str(uuid4()), checkout_epoch=self.broker.state['epoch'])
        self.assertTrue(reply['ok'], reply)
        return dict(client_id=client, lease_token=reply['lease_token'])

    def begin(self, owner, **fields):
        return self.call('begin_operation', **owner, sequence=1, budget_seconds=1, **fields)

    def assert_unverified_release_allows_new_admission(self):
        event = next(e for e in self.store.history() if e['event'] == 'operation_expired')
        self.assertIs(event['hardware_quiescence_verified'], False)
        next_owner = self.checkout('replacement')
        self.assertTrue(self.begin(next_owner)['ok'])

    def test_executor_exit_allows_reassignment_without_fence(self):
        owner = self.checkout('original')
        self.assertTrue(self.begin(owner, executor_pid=42)['ok'])
        self.dead = True
        self.call('status')
        self.assert_unverified_release_allows_new_admission()

    def test_deadline_plus_grace_allows_reassignment_without_fence(self):
        owner = self.checkout('original')
        self.assertTrue(self.begin(owner)['ok'])
        self.clock = 1201
        self.call('status')
        self.assert_unverified_release_allows_new_admission()

    def test_revoke_active_retry_is_receipt_not_new_admission(self):
        owner = self.checkout('original')
        original = self.begin(owner)
        self.call('revoke', admin_token=self.store.admin)
        retry = self.begin(owner)
        self.assertEqual(retry['operation_token'], original['operation_token'])
        admissions = [e for e in self.store.history() if e['event'] == 'operation_admitted']
        self.assertEqual(len(admissions), 1)
        self.assertFalse(self.call('begin_operation', **owner, sequence=2, budget_seconds=1)['ok'])

    def test_attempt_and_uncertain_completion_do_not_imply_write(self):
        owner = self.checkout('original')
        op = self.begin(owner)
        activity = dict(**owner, operation_token=op['operation_token'], activity_id=str(uuid4()))
        self.assertTrue(self.call('begin_activity', **activity, kind='file_upload', filename='scene')['ok'])
        self.call('finish_operation', **owner, operation_token=op['operation_token'])
        outcomes = [e['outcome'] for e in reversed(self.store.history()) if e['event'] == 'board_activity']
        self.assertEqual(outcomes, ['attempted', 'uncertain'])


if __name__ == '__main__':
    unittest.main()
