"""Application admission shares the durable FIFO and never grants flash access."""
import json
import os
import secrets
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from lab_broker.broker import Broker
from lab_broker.process import Process, client_id
from lab_broker.storage import Store


class ApplicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name))
        self.addCleanup(self.store.close)
        self.clock = 1000
        self.procs = {42: Process(42, 'darwin:1:1', 1, os.getuid(), 'python', False),
                      43: Process(43, 'darwin:2:1', 1, os.getuid(), 'bash', True)}
        self.key = secrets.token_hex(32)
        self.start()

    def start(self):
        self.broker = Broker(self.store, now=lambda: self.clock, boot='test',
                             inspect=self.procs.get, exited=lambda pid: pid is not None and pid not in self.procs)

    def call(self, command, **fields):
        return self.broker.handle(dict(version=1, command=command, **fields))

    def admin(self, command, **fields):
        return self.call(command, admin_token=self.store.admin, **fields)

    def register(self, key=None):
        return self.admin('register_app', app_name='raster-engine', app_key=key or self.key)

    def checkout(self, client, **fields):
        return dict(client_id=client, display_name='test', checkout_id=str(uuid4()),
                    checkout_epoch=self.broker.state['epoch'], **fields)

    def app(self, key=None):
        return self.checkout('app:raster-engine:' + uuid4().hex, app_key=key or self.key,
                             app_process=self.procs[42].ref)

    def admit(self, lease):
        return self.call('begin_operation', **lease, sequence=1, budget_seconds=60)

    def lease(self, checkout):
        return dict(client_id=checkout['client_id'], lease_token=self.call('checkout', **checkout)['lease_token'])

    def test_registration_is_private_persistent_and_not_authorization(self):
        self.assertEqual(self.call('checkout', **self.app())['code'], 'app_unknown')
        self.assertEqual(self.call('register_app', app_name='raster-engine', app_key=self.key)['code'], 'unauthorized_admin')
        self.assertTrue(self.register()['ok'])
        self.assertEqual(self.call('checkout', **self.app())['code'], 'unauthorized')
        self.admin('authorize')
        self.assertEqual(self.call('checkout', **self.app(secrets.token_hex(32)))['code'], 'app_credential_invalid')
        bad = self.app(); bad.pop('app_key')
        self.assertEqual(self.call('checkout', **bad)['code'], 'app_credential_invalid')
        bad = self.app(); bad['app_process']['birth'] = 'darwin:9:9'
        self.assertEqual(self.call('checkout', **bad)['code'], 'app_process_invalid')
        bad = self.app(); bad['t3'] = dict(thread_id='fake', display_name='fake')
        self.assertEqual(self.call('checkout', **bad)['code'], 'invalid_request')
        self.assertTrue(self.register()['ok'])
        self.assertEqual(self.register(secrets.token_hex(32))['code'], 'app_already_registered')
        self.start()
        self.assertEqual(self.admin('list_apps')['applications'], [dict(name='raster-engine', revoked=False)])
        self.assertEqual(self.call('checkout', **self.app())['code'], 'unauthorized')
        self.admin('authorize')
        self.assertTrue(self.call('checkout', **self.app())['ok'])
        for data in (self.store.load(), self.call('status'), self.call('history'), self.admin('list_apps')):
            self.assertNotIn(self.key, json.dumps(data))

    def test_fifo_shell_agent_application_and_revocation(self):
        self.register(); self.admin('authorize')
        ref = self.procs[43].ref
        self.admin('authorize_shell', shell=ref)
        shell = self.lease(self.checkout(client_id(ref), shell=ref))
        app, agent = self.app(), self.checkout('agent')
        a = self.call('checkout', **app)['ticket']
        b = self.call('checkout', **agent)['ticket']
        self.call('check_in', **shell)
        self.assertEqual(self.call('checkout', **agent, ticket=b)['ticket'], b)
        lease = self.lease(dict(app, ticket=a))
        op = self.admit(lease)['operation_token']
        waiting = self.app()
        self.call('checkout', **waiting)
        self.assertTrue(self.admin('revoke_app', app_name='raster-engine')['ok'])
        status = self.call('status')
        self.assertTrue(status['draining'] and status['operation_unresolved'])
        self.assertEqual([w['client_id'] for w in status['waiting']], ['agent'])
        self.assertEqual(self.admit(lease)['code'], 'app_revoked')
        self.assertEqual(self.call('checkout', **waiting)['code'], 'app_revoked')
        self.assertEqual(self.register()['code'], 'app_key_revoked')
        new_key = secrets.token_hex(32)
        self.assertTrue(self.register(new_key)['ok'])
        self.assertEqual(self.admit(lease)['code'], 'app_revoked')
        self.assertEqual(self.call('checkout', **self.app())['code'], 'app_credential_invalid')
        self.assertTrue(self.call('finish_operation', **lease, operation_token=op)['ok'])
        self.assertIsNone(self.call('status')['owner'])
        self.assertIn('lease_token', self.call('checkout', **agent, ticket=b))
        self.start()
        self.admin('authorize')
        self.assertEqual(self.call('checkout', **self.app())['code'], 'app_credential_invalid')
        self.assertTrue(self.call('checkout', **self.app(new_key))['ok'])

    def test_dead_executor_does_not_claim_quiescence_and_one_operation(self):
        self.register(); self.admin('authorize')
        lease = self.lease(self.app())
        self.assertEqual(self.call('begin_capture', **lease)['code'], 'invalid_request')
        self.assertEqual(self.call('begin_operation', **lease, sequence=1, budget_seconds=60, executor_pid=42)['code'], 'invalid_request')
        self.assertTrue(self.admit(lease)['ok'])
        self.procs.pop(42)
        self.call('check_in', **lease)
        self.assertTrue(self.call('status')['operation_unresolved'])
        self.clock += 1259
        self.assertTrue(self.call('status')['operation_unresolved'])
        self.clock += 1
        self.assertFalse(self.call('status')['operation_unresolved'])
        self.assertIsNone(self.call('status')['owner'])
        self.procs[42] = Process(42, 'darwin:3:1', 1, os.getuid(), 'python', False)
        lease = self.lease(self.app())
        op = self.admit(lease)['operation_token']
        self.call('finish_operation', **lease, operation_token=op)
        self.assertFalse(self.admit(lease)['ok'])
        self.assertFalse(self.call('begin_operation', **lease, sequence=2, budget_seconds=60)['ok'])
        self.clock += 30
        self.assertIsNone(self.call('status')['owner'])
