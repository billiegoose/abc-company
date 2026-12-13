"""Provider identity and camera regressions without production state or hardware."""
from argparse import Namespace
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import quote
from uuid import uuid4

import agent_client
import applepie

THREAD = 'thread:delegated-task:command%3Amcp%3Aexample%3Adelegate-task%3Afixture'
ENVIRONMENT = 'environment-one'


def projection(thread=THREAD, environment=ENVIRONMENT, provider='codex', title='Native fixture'):
    url = f'https://app.t3.codes/threads/{environment}/{quote(thread, safe="")}'
    return dict(thread=dict(threadId=thread, providerInstanceId=provider, title=title,
                            link=f'[{url}]({url})'))


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'T3CODE_THREAD_ID': THREAD, 'T3CODE_CLI_PATH': '/fixture/t3'}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.run = patch('agent_client.subprocess.run').start()
        self.addCleanup(patch.stopall)
        self.answer(projection())

    def answer(self, data):
        self.run.return_value = subprocess.CompletedProcess([], 0, json.dumps(data), '')

    def test_native_stable_distinct_and_percent_encoded(self):
        first = agent_client.resolve()
        self.assertEqual(first, agent_client.resolve())
        self.assertEqual(first.thread_id, THREAD)
        self.assertEqual(first.provider, 'codex')
        self.assertEqual(first.environment_id, ENVIRONMENT)
        self.assertEqual(first.display_name, 'Native fixture')
        self.assertEqual(first.client_id, 't3-codex:' + hashlib.sha256((ENVIRONMENT+'\0'+THREAD).encode()).hexdigest())
        self.assertEqual(self.run.call_args.args[0], ['/fixture/t3', 'thread', 'show', '--json', '--messages', '0', THREAD])
        self.answer(projection(environment='environment-two'))
        self.assertNotEqual(agent_client.resolve().client_id, first.client_id)
        with patch.dict(os.environ, T3CODE_THREAD_ID='other-thread'):
            self.answer(projection(thread='other-thread'))
            self.assertNotEqual(agent_client.resolve().client_id, first.client_id)

    def test_missing_bad_conflicting_identity_never_falls_back(self):
        for env in ({'T3CODE_THREAD_ID': ''}, {'CODEX_THREAD_ID': 'native-only'},
                    {'T3_ACP_MCP_ENDPOINT': 'present'}, {'T3CODE_THREAD_ID': THREAD, 'ANANA_LAB_CLIENT_ID': 'local'},
                    {'ANANA_LAB_CLIENT_ID': 't3-codex:pretend'}, {'PGC_SESSION_ID': ''}):
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True), self.assertRaises(applepie.LeaseError):
                applepie.agent_session()
        for data in (projection(thread='other'), projection(provider='claude'), {'thread': None},
                     {'thread': dict(projection()['thread'], link='https://example.org/threads/e/t')},
                     {'thread': dict(projection()['thread'], link='https://app.t3.codes/threads/e/other')}):
            self.answer(data)
            with self.assertRaises(applepie.LeaseError):
                applepie.agent_session()
        self.run.side_effect = subprocess.TimeoutExpired('t3', 10)
        with self.assertRaises(applepie.LeaseError):
            applepie.agent_session()

    def test_pgc_compatibility_and_conflict(self):
        with patch.dict(os.environ, {'PGC_SESSION_ID': 'acp-session'}, clear=True):
            self.assertEqual(applepie.session_id(), 'acp-session')
        with patch.dict(os.environ, PGC_SESSION_ID='acp-session'):
            with self.assertRaises(applepie.LeaseError):
                applepie.session_id()
            self.answer(projection(provider='acpRegistry_poor_girl_s_codex'))
            agent = agent_client.resolve()
            self.assertEqual(agent.client_id, 'acp-session')
            self.assertEqual(agent.checkout_fields(None, None)['provider'], 'pgc')
            self.assertEqual(agent.checkout_fields(None, None)['thread_id'], THREAD)
            with self.assertRaises(agent_client.IdentityError):
                agent.checkout_fields('different', None)

    def test_application_namespace_and_mixed_identities_fail_closed(self):
        for env in ({'PGC_SESSION_ID': 'app:raster-engine:' + 'a'*32},
                    {'ANANA_LAB_CLIENT_ID': 'app:raster-engine:' + 'a'*32},
                    {'PGC_SESSION_ID': 'pgc-session', 'ANANA_LAB_APPLICATION': 'raster-engine'},
                    {'ANANA_LAB_CLIENT_ID': 'generic', 'ANANA_LAB_APPLICATION': 'raster-engine'},
                    {'T3CODE_THREAD_ID': THREAD, 'ANANA_LAB_APPLICATION': 'raster-engine'},
                    {'CODEX_THREAD_ID': 'native-only', 'ANANA_LAB_APPLICATION': 'raster-engine'},
                    {'T3_ACP_MCP_ENDPOINT': 'present', 'ANANA_LAB_APPLICATION': 'raster-engine'}):
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True), patch('applepie.request') as request, patch('applepie.terminal_identity') as terminal:
                with self.assertRaises(applepie.LeaseError):
                    applepie.session_id()
                with self.assertRaises(applepie.LeaseError), applepie.checkout_for_operation():
                    self.fail('mixed identity admitted')
                request.assert_not_called()
                terminal.assert_not_called()
        with patch.dict(os.environ, {'ANANA_LAB_APPLICATION': 'raster-engine'}, clear=True), patch('applepie.request') as request, patch('applepie.terminal_identity') as terminal:
            with self.assertRaises(applepie.LeaseError):
                applepie.session_id()
            with self.assertRaises(applepie.LeaseError):
                applepie.capture_command('board')
            for action in ('checkout', 'authorize-shell', 'register-app', 'revoke-app', 'list-apps'):
                with self.assertRaises(applepie.LeaseError):
                    applepie.lease_command(Namespace(action=action, shell=True, name='raster-engine'))
            request.assert_not_called()
            terminal.assert_not_called()
        self.answer(projection(provider='acpRegistry_poor_girl_s_codex'))
        with patch.dict(os.environ, {'PGC_SESSION_ID': 'app:raster-engine:' + 'a'*32, 'T3CODE_THREAD_ID': THREAD}, clear=True):
            with self.assertRaises(applepie.LeaseError):
                applepie.session_id()

    def test_thread_name_change_does_not_change_client_id(self):
        first = agent_client.resolve()
        self.answer(projection(title='Renamed thread'))
        self.assertEqual(agent_client.resolve().client_id, first.client_id)
        with self.assertRaises(agent_client.IdentityError):
            first.checkout_fields('other', None)


class CameraTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.capture = self.root / 'captures'
        self.capture.mkdir(mode=0o700)
        self.path = self.capture / f'board-{uuid4()}.jpg'
        self.data = b'\xff\xd8fixture\xff\xd9'
        self.path.write_bytes(self.data)
        self.path.chmod(0o600)
        self.lease = str(uuid4())
        self.session = 't3-codex:' + 'a'*64
        for target, value in [('applepie.app_directory', self.root), ('applepie.session_id', self.session)]:
            fixture = patch(target, return_value=value)
            fixture.start()
            self.addCleanup(fixture.stop)
        self.request = patch('applepie.request').start()
        self.addCleanup(patch.stopall)
        self.response = dict(camera='board', filename=str(self.path), byte_count=len(self.data), sha256=hashlib.sha256(self.data).hexdigest())
        self.request.return_value = self.response

    def checkout(self):
        with applepie.credentials(self.session) as (state, save):
            state['lease_token'] = self.lease
            save()

    def test_camera_requires_lease_and_returns_only_verified_path(self):
        with self.assertRaisesRegex(applepie.LeaseError, 'check out'):
            applepie.capture_command('board')
        self.request.assert_not_called()
        self.checkout()
        with redirect_stdout(io.StringIO()) as out:
            applepie.capture_command('board')
        self.assertEqual(out.getvalue().strip(), str(self.path))
        self.request.assert_called_once_with(self.session, 'capture', timeout=22, lease_token=self.lease, camera='board')

    def test_denial_and_invalid_artifact(self):
        self.checkout()
        for changed in (dict(camera='monitor'), dict(filename='/tmp/other.jpg'), dict(byte_count=0), dict(sha256='bad')):
            self.request.return_value = dict(self.response, **changed)
            with self.assertRaisesRegex(applepie.LeaseError, 'invalid or unavailable'):
                applepie.capture_command('board')
        self.request.return_value = self.response
        original = self.path.with_suffix('.old')
        self.path.rename(original)
        self.path.symlink_to(original)
        with self.assertRaises(applepie.LeaseError):
            applepie.capture_command('board')
        self.request.side_effect = applepie.Denied('camera_not_allowed')
        with self.assertRaisesRegex(applepie.Denied, 'camera_not_allowed'):
            applepie.capture_command('board')


if __name__ == '__main__':
    unittest.main()
