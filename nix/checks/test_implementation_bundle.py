"""Exercise the immutable/native boundary without proprietary tools or hardware."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('bundle', Path(__file__).resolve().parents[1]/'packages/implementation-bundle.py')
bundle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)
PART = 'xc7a35tcpg236-1'


class ImplementationBundle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.elab = self.root/'elab'
        top = self.elab/'rtl/top'
        top.mkdir(parents=True)
        (top/'top.vhd').write_text('entity top is end;')
        (top/'top_yosys.ys').write_text('ghdl --std=08 -frelaxed ../top/top.vhd -e top\nsynth_xilinx -flatten -abc9 -arch xc7 -top top\nwrite_json top.json\n')
        bundle.write(self.elab/'rtl-files.json', ['rtl/top/top.vhd'])
        bundle.write(self.elab/'top.json', {'entity': 'top', 'language': 'vhdl', 'standard': '08', 'source': 'rtl/top/top.vhd'})
        (self.elab/'pins.xdc').write_text('pins')
        (self.elab/'clocks.py').write_text('ctx.addClock("clk", 100.0)\n')
        bundle.write(self.elab/'clocks.json', {'unit': 'MHz', 'clocks': {'clk': 100.0}})
        self.seal(self.elab, 'elaborate')

    def receipt(self, stage):
        return dict(schema=1, stage=stage, backend='openxc7', device=PART, options={'pinAudit': False}, tools={})

    def seal(self, root, stage):
        manifest = self.receipt(stage)
        bundle.write(root/'input-receipt.json', manifest)
        manifest.update(status='succeeded', artifacts=list(bundle.inventory(root).values()))
        bundle.write(root/'stage-manifest.json', manifest)

    def publish(self, stage, prior, native, out):
        receipt = self.root/'receipt.json'
        bundle.write(receipt, self.receipt(stage))
        log = self.root/'log'
        log.write_text('completed')
        bundle.publish(stage, prior, native, out, receipt, log)

    def test_roundtrip_and_separate_payloads(self):
        original = bundle.inventory(self.elab)
        native = self.root/'native-map'
        bundle.prepare('map', self.elab, native, PART)
        top = native/'pipelinec/top'
        self.assertEqual((top/'top.vhd').read_text(), 'entity top is end;')
        # Native map output contains only implementation products.
        (top/'top.vhd').unlink()
        (top/'top_yosys.ys').unlink()
        (top/'top.json').write_text('{}')
        (top/'normalization-audit.json').write_text('[]')
        mapped = self.root/'mapped'
        self.publish('map', self.elab, native, mapped)
        bundle.verify(mapped, 'map', PART)
        self.assertTrue((mapped/'reports/mapping/normalization-audit.json').is_file())
        self.assertFalse((mapped/'rtl').exists())
        self.assertEqual(bundle.inventory(self.elab), original)
        native = self.root/'native-route'
        bundle.prepare('route', mapped, native, PART)
        top = native/'pipelinec/top'
        for name in ('timing.json', 'routed.json', 'top.fasm'):
            (top/name).write_text('result')
        (native/'route.log').write_text('final timing')
        routed = self.root/'routed'
        self.publish('route', mapped, native, routed)
        bundle.verify(routed, 'route', PART)
        self.assertFalse((routed/'netlist.json').exists())
        self.assertEqual((routed/'reports/route.log').read_text(), 'final timing')
        self.assertEqual(bundle.load(routed/'input-receipt.json')['inputs']['upstream']['manifestSha256'], bundle.sha(mapped/'stage-manifest.json'))

    def test_tampering_rejected(self):
        (self.elab/'rtl/top/top.vhd').write_text('tampered')
        with self.assertRaisesRegex(ValueError, 'digest mismatch'):
            bundle.prepare('map', self.elab, self.root/'native', PART)

    def test_undeclared_file_and_symlink_rejected(self):
        extra = self.elab/'extra'
        extra.write_text('extra')
        with self.assertRaises(ValueError): bundle.verify(self.elab, 'elaborate', PART)
        extra.unlink()
        extra.symlink_to(self.elab/'pins.xdc')
        with self.assertRaises(ValueError): bundle.verify(self.elab, 'elaborate', PART)

    def test_resealed_wrong_command_rejected(self):
        with (self.elab/'rtl/top/top_yosys.ys').open('a') as f: f.write('shell unexpected\n')
        self.seal(self.elab, 'elaborate')
        with self.assertRaisesRegex(ValueError, 'mapping handoff'):
            bundle.prepare('map', self.elab, self.root/'native', PART)

    def test_wrong_stage_or_part_rejected(self):
        for stage, part in [('map', PART), ('elaborate', 'other')]:
            with self.assertRaisesRegex(ValueError, 'stage identity'):
                bundle.verify(self.elab, stage, part)


if __name__ == '__main__': unittest.main()
