import copy
from contextlib import contextmanager, nullcontext, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from build_manifest import digest
from vivado_backend import VivadoContainer
from vivado_identity import (build_identity, main, observe, private_session,
                             publish, settings, verified_session, verify, SCRIPTS)


class VivadoIdentityTests(unittest.TestCase):
    def test_receipt_rejects_each_changed_input(self):
        identity = {key: {'sha256': 'a'*64} for key in
                    ('installation', 'runtime', 'device_data', 'execution', 'vivado')}
        identity['scripts'] = [{'path': name, 'bytes': 10, 'sha256': 'a'*64} for name in SCRIPTS]
        receipt = {'identity': identity, 'sha256': digest(identity)}
        self.assertEqual(verify(receipt, receipt), receipt['sha256'])
        for key in identity:
            with self.subTest(key=key):
                changed = copy.deepcopy(identity)
                if key == 'scripts':
                    next(row for row in changed[key] if row['path'].endswith('implement.tcl'))['sha256'] = 'b'*64
                else:
                    changed[key]['sha256'] = 'b'*64
                with self.assertRaisesRegex(ValueError, 'input changed'):
                    verify(receipt, {'identity': changed, 'sha256': digest(changed)})
                with self.assertRaisesRegex(ValueError, 'receipt digest'):
                    verify({'identity': changed, 'sha256': receipt['sha256']}, receipt)

    def test_host_script_changes_do_not_change_enrolled_vendor_input(self):
        identity = {'installation': {'sha256': 'a'*64}, 'scripts': [{'path': name, 'bytes': 10, 'sha256': 'a'*64} for name in SCRIPTS]}
        receipt = {'identity': identity, 'sha256': digest(identity)}
        current = copy.deepcopy(identity)
        next(row for row in current['scripts'] if row['path'] == 'bounded_podman.py')['sha256'] = 'b'*64
        self.assertEqual(verify(receipt, {'identity': current, 'sha256': digest(current)}), receipt['sha256'])
        current['scripts'] = [row for row in current['scripts'] if not row['path'].endswith('implement.tcl')]
        with self.assertRaisesRegex(ValueError, 'incomplete private Vivado script inventory'):
            verify(receipt, {'identity': current, 'sha256': digest(current)})

    def test_build_key_binds_effective_settings_and_scripts(self):
        guest = VivadoContainer(Mock(), Path('/tmp/attempt'), (), bounded=True)
        receipt = {'sha256': 'a'*64}
        base = build_identity(receipt, guest, [])
        for name in ('batch_seconds', 'memory_gib', 'file_size_mib', 'bounded'):
            changed = copy.copy(guest)
            setattr(changed, name, (getattr(guest, name) or 0)+1 if name != 'bounded' else False)
            self.assertNotEqual(base, build_identity(receipt, changed, []))
        self.assertNotEqual(base, build_identity(receipt, guest, ['other-script']))
        self.assertNotEqual(base, build_identity({'sha256': 'b'*64}, guest, []))
        self.assertEqual(settings(guest)['network'], 'none')

    def test_installation_change_during_probe_rejected(self):
        guest = VivadoContainer(Mock(), Path('/tmp/attempt'), (), bounded=True)
        with (patch('vivado_identity.installation_identity', side_effect=[{'sha256': 'a'}, {'sha256': 'b'}]),
              patch('vivado_identity.runtime_identity', return_value={}),
              patch('vivado_identity.device_identity', return_value={}),
              patch('vivado_identity.probe', return_value={})):
            with self.assertRaisesRegex(ValueError, 'changed during verification'):
                observe(guest)

    def test_publish_is_private_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'private'/ 'receipt.json'
            publish(path, {'sha256': 'a'})
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                publish(path, {'sha256': 'b'})
            self.assertEqual(json.loads(path.read_text()), {'sha256': 'a'})
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_private_sessions_reject_wrong_podman_connection(self):
        info = {'State': 'running', 'Rootful': False, 'Name': 'local',
                'SSHConfig': {'RemoteUsername': 'core', 'Port': 1234}}
        connection = {'Default': True, 'IsMachine': True, 'Name': 'local',
                      'URI': 'ssh://core@127.0.0.1:1234/run/user/1000/podman/podman.sock'}
        cases = [(key, {key: 'override'}, info, connection) for key in
                 ('CONTAINER_HOST', 'CONTAINER_CONNECTION', 'CONTAINER_SSHKEY')]
        cases += [('rootful machine', {}, dict(info, Rootful=True), connection),
                  ('rootful socket', {}, info, dict(connection, URI='ssh://core@127.0.0.1:1234/run/podman/podman.sock')),
                  ('different machine', {}, info, dict(connection, Name='remote')),
                  ('different port', {}, info, dict(connection, URI=connection['URI'].replace(':1234/', ':4321/'))),
                  ('non-machine API', {}, info, dict(connection, IsMachine=False))]
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'receipt.json'
            identity = {'installation': {'sha256': 'a'*64}}
            publish(path, {'identity': identity, 'sha256': digest(identity)})
            for label, env, machine_info, api in cases:
                for entry in (private_session, lambda guest: verified_session(guest, path)):
                    with (self.subTest(case=label, entry=entry),
                          patch.dict('os.environ', env, clear=True),
                          patch('nix_execution.podman_json', side_effect=[machine_info, [api]]),
                          patch('vivado_identity.observe') as observation):
                        guest = Mock(bounded=True)
                        with self.assertRaisesRegex(ValueError, 'override|rootless local machine'):
                            with entry(guest):
                                self.fail('wrong machine admitted')
                        guest.session.assert_not_called()
                        observation.assert_not_called()

    def test_valid_local_connection_allows_verified_session(self):
        info = {'State': 'running', 'Rootful': False, 'Name': 'local',
                'SSHConfig': {'RemoteUsername': 'core', 'Port': 1234}}
        connection = {'Default': True, 'IsMachine': True, 'Name': 'local',
                      'URI': 'ssh://core@127.0.0.1:1234/run/user/1000/podman/podman.sock'}
        guest = Mock(bounded=True, session=Mock(return_value=nullcontext()))
        identity = {'installation': {'sha256': 'a'*64}, 'scripts': [{'path': name, 'bytes': 10, 'sha256': 'a'*64} for name in SCRIPTS]}
        receipt = {'identity': identity, 'sha256': digest(identity)}
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'receipt.json'
            publish(path, receipt)
            with (patch.dict('os.environ', {}, clear=True),
                  patch('nix_execution.podman_json', side_effect=[info, [connection]]),
                  patch('vivado_identity.observe', return_value=receipt),
                  patch('vivado_identity.installation_identity', return_value=identity['installation'])):
                with verified_session(guest, path) as actual:
                    self.assertEqual(actual, receipt)
            guest.session.assert_called_once()

    def test_cli_enrollment_creates_missing_private_parents_under_lock(self):
        with tempfile.TemporaryDirectory() as root:
            home = Path(root)
            scratch = home/'.local/share/abc-company/vivado/2024.2'
            receipt = home/'new-private'/'nested'/'receipt.json'
            result = {'identity': {}, 'sha256': digest({})}
            active = False

            @contextmanager
            def lock():
                nonlocal active
                active = True
                try:
                    yield
                finally:
                    active = False

            def check(path, required):
                self.assertTrue(active)
                self.assertTrue(path.is_dir())
                self.assertGreater(required, 0)

            reservation = Mock(lock_scratch=lock, check_scratch=Mock(side_effect=check))
            guest = Mock(bounded=True, session=Mock(return_value=nullcontext()))
            def observe_under_lock(actual):
                self.assertTrue(active)
                self.assertTrue(scratch.is_dir())
                self.assertEqual(actual, guest)
                return result

            with (patch('pathlib.Path.home', return_value=home),
                  patch('sys.argv', ['vivado_identity.py', 'enroll', '--receipt', str(receipt)]),
                  patch('build_guard.build_guard', return_value=nullcontext(reservation)),
                  patch('vivado_identity.verify_machine_connection') as guard,
                  patch('vivado_backend.podman_storage', return_value=()),
                  patch('vivado_backend.VivadoContainer', return_value=guest),
                  patch('vivado_identity.observe', side_effect=observe_under_lock),
                  redirect_stdout(StringIO()) as output):
                main()
            self.assertEqual(guard.call_count, 2)
            self.assertEqual(json.loads(receipt.read_text()), result)
            self.assertEqual(output.getvalue().strip(), result['sha256'])
            for path in (receipt.parent, receipt.parent.parent, scratch, scratch.parent,
                         scratch.parent.parent, home/'.local/share', home/'.local'):
                self.assertEqual(path.stat().st_mode & 0o777, 0o700, str(path))
            self.assertEqual(list(scratch.iterdir()), [])

    def test_cli_rejects_connection_before_storage_or_directory_creation(self):
        with tempfile.TemporaryDirectory() as root:
            home = Path(root)
            path = home/'new'/'receipt.json'
            reservation = Mock(lock_scratch=Mock(return_value=nullcontext()))
            with (patch('pathlib.Path.home', return_value=home),
                  patch('sys.argv', ['vivado_identity.py', 'enroll', '--receipt', str(path)]),
                  patch('build_guard.build_guard', return_value=nullcontext(reservation)),
                  patch.dict('os.environ', {'CONTAINER_CONNECTION': 'other'}, clear=True),
                  patch('vivado_backend.podman_storage') as storage):
                with self.assertRaisesRegex(ValueError, 'override'):
                    main()
            storage.assert_not_called()
            reservation.check_scratch.assert_not_called()
            self.assertEqual(list(home.iterdir()), [])
