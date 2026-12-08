import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from build_manifest import digest
from vivado_backend import VivadoContainer
from vivado_identity import build_identity, observe, publish, settings, verify


class VivadoIdentityTests(unittest.TestCase):
    def test_receipt_rejects_each_changed_input(self):
        identity = {key: {'sha256': 'a'*64} for key in
                    ('installation', 'runtime', 'device_data', 'scripts', 'execution', 'vivado')}
        receipt = {'identity': identity, 'sha256': digest(identity)}
        self.assertEqual(verify(receipt, receipt), receipt['sha256'])
        for key in identity:
            with self.subTest(key=key):
                changed = copy.deepcopy(identity)
                changed[key]['sha256'] = 'b'*64
                with self.assertRaisesRegex(ValueError, 'input changed'):
                    verify(receipt, {'identity': changed, 'sha256': digest(changed)})
                with self.assertRaisesRegex(ValueError, 'receipt digest'):
                    verify({'identity': changed, 'sha256': receipt['sha256']}, receipt)

    def test_build_key_binds_effective_settings_and_scripts(self):
        guest = VivadoContainer(Mock(), Path('/tmp/attempt'), (), bounded=True)
        receipt = {'sha256': 'a'*64}
        base = build_identity(receipt, guest, [])
        for name in ('batch_seconds', 'memory_gib', 'file_size_mib', 'bounded'):
            changed = copy.copy(guest)
            setattr(changed, name, getattr(guest, name)+1 if name != 'bounded' else False)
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
