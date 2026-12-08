"""Exercise the actual acceptance-to-publication boundary without FPGA tools."""
import hashlib
import importlib.util
from pathlib import Path
import unittest
import test_implementation_replay as fixtures
from test_implementation_replay import replay, bundle, ROOT

spec = importlib.util.spec_from_file_location('pack', ROOT/'nix/packages/pack-bundle.py')
pack = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pack)


class PackingTests(unittest.TestCase):
    seal = fixtures.ReplayTests.seal
    seal_pair = fixtures.ReplayTests.seal_pair
    def setUp(self):
        fixtures.ReplayTests.setUp(self)
        bundle.write(self.mapped/'netlist.json', {'modules': {'top': self.fixture.top}})
        bundle.write(self.routed/'routed.json', self.fixture.routed)
        self.seal_pair()
        self.recipe_file = self.root/'recipe.json'
        bundle.write(self.recipe_file, self.raw)
        self.accepted = self.root/'accepted'
        self.receipt = self.root/'receipt.json'
        bundle.write(self.receipt, dict(schema=1, stage='accept', backend='openxc7', device='xc7a35tcpg236-1', system='x86_64-linux', tools={}, options={}))

    def test_failed_acceptance_prevents_preparation(self):
        for defect in ('hold', 'clock'):
            with self.subTest(defect=defect):
                if defect == 'hold':
                    (self.routed/'reports/route.log').write_text(self.fixture.log.replace('Info: Program finished', 'Info: 1 Hold/min time violations (showing 1 worst paths):\nInfo: Program finished'))
                else:
                    (self.routed/'reports/route.log').write_text(self.fixture.log)
                    self.fixture.report['fmax'].clear()
                    bundle.write(self.routed/'reports/timing.json', self.fixture.report)
                self.seal_pair()
                with self.assertRaises(ValueError):
                    replay.publish(self.mapped, self.routed, self.accepted, self.receipt, self.recipe_file)
                self.assertFalse(self.accepted.exists())
                with self.assertRaises(FileNotFoundError):
                    pack.prepare(self.mapped, self.routed, self.accepted, self.root/'scratch', 'xc7a35tcpg236-1', self.recipe_file)
                self.assertFalse((self.root/'scratch').exists())

    def test_gate_rejects_changed_route_even_if_resealed(self):
        replay.publish(self.mapped, self.routed, self.accepted, self.receipt, self.recipe_file)
        pack.prepare(self.mapped, self.routed, self.accepted, self.root/'scratch', 'xc7a35tcpg236-1', self.recipe_file)
        (self.routed/'top.fasm').write_text('different route')
        self.seal_pair()
        with self.assertRaisesRegex(ValueError, 'does not bind exact packing inputs'):
            pack.prepare(self.mapped, self.routed, self.accepted, self.root/'rejected', 'xc7a35tcpg236-1', self.recipe_file)
        self.assertFalse((self.root/'rejected').exists())

    def test_gate_rejects_different_evaluated_recipe(self):
        replay.publish(self.mapped, self.routed, self.accepted, self.receipt, self.recipe_file)
        self.assertEqual(bundle.load(self.accepted/'acceptance.json')['recipe_sha256'], bundle.sha(self.recipe_file))
        pack.prepare(self.mapped, self.routed, self.accepted, self.root/'scratch', 'xc7a35tcpg236-1', self.recipe_file)
        changed = self.root/'changed.json'
        bundle.write(changed, dict(self.raw, aliases=['changed']))
        with self.assertRaisesRegex(ValueError, 'does not bind exact packing inputs'):
            pack.prepare(self.mapped, self.routed, self.accepted, self.root/'rejected', 'xc7a35tcpg236-1', changed)
        self.assertFalse((self.root/'rejected').exists())

    def test_device_mismatch_blocks_publication(self):
        replay.publish(self.mapped, self.routed, self.accepted, self.receipt, self.recipe_file)
        native = self.root/'native-pack/pipelinec/top'
        native.mkdir(parents=True)
        (native/'top.bit').write_bytes(b'wrong device')
        out = self.root/'published'
        with self.assertRaisesRegex(ValueError, 'device identity mismatch'):
            pack.publish(self.mapped, self.routed, self.accepted, native.parents[1], out, self.receipt, self.root/'log', self.recipe_file)
        self.assertFalse(out.exists())

    def test_configuration_excludes_only_header(self):
        sync = bytes.fromhex('aa995566')
        a = pack.configuration(b'date A'+sync+b'abcd')
        b = pack.configuration(b'date B'+sync+b'abcd')
        self.assertEqual(a['configurationSha256'], hashlib.sha256(b'abcd').hexdigest())
        self.assertEqual(a['configurationSha256'], b['configurationSha256'])
        self.assertNotEqual(a['headerSha256'], b['headerSha256'])
        with self.assertRaises(ValueError):
            pack.configuration(sync+b'abc')


if __name__ == '__main__':
    unittest.main()
