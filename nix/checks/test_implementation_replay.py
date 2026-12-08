"""Replay real native acceptance logic through independently sealed bundles."""
import importlib.util
import json
from pathlib import Path
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[2]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


replay = load_module('replay', ROOT/'nix/checks/verify-blink-implementation.py')
bundle = replay.bundle
fixture = load_module('acceptance_fixture', ROOT/'tools/fpgatool/tests/test_openxc7_acceptance.py')
from transforms import post_map
from acceptance import indicator_pin_map
from recipes import parse_implementation


class ReplayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.raw = tomllib.loads((ROOT/'tools/fpgatool/targets/blink/target.toml').read_text())
        self.raw['implementation'].pop('verify', None)
        self.raw['implementation'].pop('transforms', None)
        self.raw['implementation'].pop('padding', None)
        self.raw['implementation'].pop('buffer_parity', None)
        self.raw['implementation'].pop('fixed_elaboration', None)
        self.raw['implementation']['synthesis'] = 'auto-pipelined'
        self.raw['implementation']['timing_model'] = 'pinned-default'
        self.raw['acceptance'] = dict(max_hold_violations=0, require_device_id=True, clocks={'board': 100.0})
        self.fixture = fixture.AcceptanceTests()
        self.fixture.setUp()
        self.mapped = self.root/'mapped'
        self.routed = self.root/'routed'
        self.mapped.mkdir()
        self.routed.mkdir()
        for stage in (self.mapped, self.routed):
            (stage/'pins.xdc').write_text((ROOT/'tools/fpgatool/boards/basys3/pins.xdc').read_text())
            (stage/'clocks.py').write_text('ctx.addClock("clk", 100.0)\n')
            bundle.write(stage/'clocks.json', {'unit': 'MHz', 'clocks': {'clk': 100.0}})
        (self.routed/'reports').mkdir()
        bundle.write(self.routed/'reports/timing.json', self.fixture.report)
        (self.routed/'reports/route.log').write_text(self.fixture.log)
        (self.routed/'top.fasm').write_text('fixture')

    def seal(self, root, stage, options, inputs=None):
        receipt = dict(schema=1, stage=stage, backend='openxc7', device='xc7a35tcpg236-1', options=options, tools={})
        if inputs is not None:
            receipt['inputs'] = inputs
        bundle.write(root/'input-receipt.json', receipt)
        bundle.write(root/'stage-manifest.json', dict(receipt, status='succeeded', artifacts=list(bundle.inventory(root).values())))

    def seal_pair(self):
        impl = parse_implementation(self.raw['implementation'], self.raw['backend'])
        self.seal(self.mapped, 'map', replay.config_for(impl))
        self.seal(self.routed, 'route', dict(seed=1, timingModel=impl.timing_model, pinAudit=bool(impl.verify)),
                  {'upstream': {'storePath': str(self.mapped), 'manifestSha256': bundle.sha(self.mapped/'stage-manifest.json')}})

    def normalized(self):
        self.raw['implementation']['transforms'] = ['normalize-xc7']
        impl = parse_implementation(self.raw['implementation'], self.raw['backend'])
        native = self.root/'native'
        native.mkdir()
        self.fixture.top['cells']['scope'] = {'type': '$scopeinfo', 'connections': {}}
        bundle.write(native/'top.json', {'modules': {'top': self.fixture.top}})
        post_map(native, replay.config_for(impl))
        (self.mapped/'reports/mapping').mkdir(parents=True)
        bundle.copy(native/'top.json', self.mapped/'netlist.json')
        for name in ('mapped-before-normalization.json', 'normalization-audit.json'):
            bundle.copy(native/name, self.mapped/'reports/mapping'/name)
        bundle.write(self.routed/'routed.json', self.fixture.routed)
        self.seal_pair()

    def test_normalization_replayed(self):
        self.normalized()
        result = replay.check(self.mapped, self.routed, raw=self.raw)
        self.assertEqual(result['evidence']['normalization'], [])
        self.assertEqual(result['evidence']['routing'], 'passed')

    def test_normalization_missing_or_false_evidence_fails(self):
        self.normalized()
        audit = self.mapped/'reports/mapping/normalization-audit.json'
        audit.write_text('["invented-repair"]')
        self.seal_pair()
        with self.assertRaisesRegex(ValueError, 'normalization evidence differs'):
            replay.check(self.mapped, self.routed, raw=self.raw)
        audit.unlink()
        self.seal_pair()
        with self.assertRaisesRegex(ValueError, 'missing regular artifact'):
            replay.check(self.mapped, self.routed, raw=self.raw)

    def test_hold_and_missing_clock_block_acceptance(self):
        bundle.write(self.mapped/'netlist.json', {'modules': {'top': self.fixture.top}})
        bundle.write(self.routed/'routed.json', self.fixture.routed)
        self.seal_pair()
        replay.check(self.mapped, self.routed, raw=self.raw)
        log = self.routed/'reports/route.log'
        log.write_text(self.fixture.log.replace('Info: Program finished', 'Info: 1 Hold/min time violations (showing 1 worst paths):\nInfo: Program finished'))
        self.seal_pair()
        with self.assertRaisesRegex(ValueError, 'hold timing failed'):
            replay.check(self.mapped, self.routed, raw=self.raw)
        log.write_text(self.fixture.log)
        self.fixture.report['fmax'].clear()
        bundle.write(self.routed/'reports/timing.json', self.fixture.report)
        self.seal_pair()
        with self.assertRaisesRegex(ValueError, 'expected exactly one match'):
            replay.check(self.mapped, self.routed, raw=self.raw)

    def test_optional_pin_audit_replayed(self):
        self.raw['implementation']['verify'] = 'parity-auto'
        bundle.write(self.mapped/'netlist.json', {'modules': {'top': self.fixture.top}})
        expected = indicator_pin_map((ROOT/'tools/fpgatool/boards/basys3/pins.xdc').read_text())
        top = self.fixture.routed['modules']['top']
        top['ports'] = {}
        rows = ['site,pin']
        for i, (name, pin) in enumerate(expected.items()):
            site = f'IOB_X0Y{i}'
            bits = [100+i]
            top['ports'][name] = dict(bits=bits, direction='input' if name == 'clk_100p0' else 'output')
            top['cells'][name] = dict(type='PAD', connections={'PAD': bits}, attributes={'NEXTPNR_BEL': site+'/IOB33.PAD', 'LOC': pin, 'IOSTANDARD': 'LVCMOS33'})
            rows.append(f'{site},{pin}')
        csv = self.routed/'reports/package_pins.csv'
        csv.write_text('\n'.join(rows)+'\n')
        # The timing fixture is intentionally minimal; the pin checker also
        # needs the types of packed non-pad cells.
        for cell in top['cells'].values():
            cell.setdefault('type', 'SLICE_FFX')
        bundle.write(self.routed/'routed.json', self.fixture.routed)
        self.seal_pair()
        self.assertEqual(replay.check(self.mapped, self.routed, raw=self.raw)['evidence']['pins'], expected)
        csv.unlink()
        self.seal_pair()
        with self.assertRaisesRegex(ValueError, 'missing regular artifact'):
            replay.check(self.mapped, self.routed, raw=self.raw)


if __name__ == '__main__':
    unittest.main()
