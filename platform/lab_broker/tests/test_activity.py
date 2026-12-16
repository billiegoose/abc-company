"""Durable typed activity records, independently of any physical transport."""
import json
import sqlite3
from uuid import uuid4
from test_broker import PolicyTests


class ActivityTests(PolicyTests):
    def activity(self, owner, op, key=None, **fields):
        return dict(**owner, operation_token=op['operation_token'], activity_id=key or str(uuid4()), **fields)

    def rows(self):
        return [e for e in reversed(self.store.history()) if e['event'] == 'board_activity']

    def test_activity_identity_and_exact_retries(self):
        owner = self.owner()
        op = self.begin(owner)
        request = self.activity(owner, op)
        fields = dict(kind='file_upload', filename='logical.txt', source_basename='source.txt', artifact_sha256='a'*64)
        for _ in range(2):
            self.assertTrue(self.call('begin_activity', **request, **fields)['ok'])
        self.assertFalse(self.call('begin_activity', **request, **dict(fields, filename='other'))['ok'])
        self.assertFalse(self.call('end_activity', **dict(request, client_id='intruder'), outcome='successful', evidence='content_commit')['ok'])
        self.assertFalse(self.call('end_activity', **request, outcome='successful', evidence='fpga_done')['ok'])
        for _ in range(2):
            self.assertTrue(self.call('end_activity', **request, outcome='successful', evidence='content_commit')['ok'])
        self.assertFalse(self.call('end_activity', **request, outcome='failed', evidence='rejected_or_failed')['ok'])
        second = dict(request, activity_id=str(uuid4()))
        self.assertTrue(self.call('begin_activity', **second, **fields)['ok'])
        self.assertTrue(self.call('end_activity', **second, outcome='no_op', evidence='already_current')['ok'])
        self.call('finish_operation', **owner, operation_token=op['operation_token'])
        rows = self.rows()
        self.assertEqual([e['outcome'] for e in rows], ['attempted','successful','attempted','no_op'])
        self.assertEqual(len({e['activity_id'] for e in rows}), 2)
        self.assertEqual(len({e['operation_id'] for e in rows}), 1)
        self.assertEqual({e['client']['client_id'] for e in rows}, {'build'})
        for secret in (owner['lease_token'], op['operation_token'], self.store.admin):
            self.assertNotIn(secret, json.dumps(rows))

    def test_activity_rejects_camera_and_arbitrary_metadata(self):
        owner = self.owner()
        camera = self.call('begin_capture', **owner)
        request = self.activity(owner, camera)
        self.assertFalse(self.call('begin_activity', **request, kind='configuration_sram', filename='demo.bit')['ok'])
        self.call('finish_operation', **owner, operation_token=camera['operation_token'])
        op = self.begin(owner)
        request = self.activity(owner, op)
        for fields in (dict(filename='/private/test.bit'), dict(filename='x', client={'client_id':'forged'}), dict(filename='x', artifact_sha256='secret'), dict(filename='x', source_basename='../private')):
            self.assertFalse(self.call('begin_activity', **request, kind='configuration_sram', **fields)['ok'])
        self.assertEqual(self.rows(), [])

    def test_activity_interruption_and_finish_are_not_success(self):
        owner = self.owner()
        op = self.begin(owner)
        request = self.activity(owner, op)
        self.call('begin_activity', **request, kind='raw_flash', filename='data.bin')
        self.call('finish_operation', **owner, operation_token=op['operation_token'])
        self.assertEqual([e['outcome'] for e in self.rows()], ['attempted','uncertain'])
        op = self.begin(owner, sequence=2)
        request = self.activity(owner, op)
        self.call('begin_activity', **request, kind='configuration_sram', filename='demo.bit')
        self.start()
        self.start()
        self.assertEqual([e['outcome'] for e in self.rows()], ['attempted','uncertain','attempted','uncertain'])
        self.assertTrue(self.call('status')['operation_unresolved'])
        self.assertFalse(self.call('end_activity', **request, outcome='successful', evidence='fpga_done')['ok'])

    def test_activity_admission_commit_delay_cannot_authorize_expired_work(self):
        owner = self.owner()
        op = self.begin(owner)
        request = self.activity(owner, op)
        save = self.store.save
        def delayed(state, events):
            save(state, events)
            self.clock += 60
        self.store.save = delayed
        reply = self.call('begin_activity', **request, kind='raw_flash', filename='data.bin')
        self.assertEqual(reply['code'], 'operation_overdue')
        self.store.save = save
        self.call('finish_operation', **owner, operation_token=op['operation_token'])
        self.assertEqual([e['outcome'] for e in self.rows()], ['attempted', 'uncertain'])

    def test_activity_commit_failure_recovers_as_uncertain(self):
        owner = self.owner()
        op = self.begin(owner)
        request = self.activity(owner, op)
        self.call('begin_activity', **request, kind='raw_flash', filename='data.bin')
        self.store.db.execute("CREATE TRIGGER activity_failure BEFORE INSERT ON events WHEN json_extract(NEW.body, '$.outcome')='successful' BEGIN SELECT RAISE(ABORT, 'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.call('end_activity', **request, outcome='successful', evidence='programmer_readback')
        self.start()
        self.assertEqual([e['outcome'] for e in self.rows()], ['attempted','uncertain'])

# Import the base policy fixture without discovering its entire suite twice.
del PolicyTests
