import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('publish_rtl', Path(__file__).resolve().parents[1]/'packages/publish-rtl.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class Publish(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.native = self.root/'native'
        (self.native/'top').mkdir(parents=True)
        (self.native/'top/top.vhd').write_text('entity top is end;\n')
        (self.native/'vhdl_files.txt').write_text('top/top.vhd\n')
        (self.native/'top/top_yosys.ys').write_text('ghdl --std=08 -frelaxed ../top/top.vhd -e top\nsynth_xilinx -flatten -abc9 -arch xc7 -top top\nwrite_json top.json\n')
        (self.native/'clocks.py').write_text('ctx.addClock("clk", 100.0)\n')
        self.source = self.root/'source'; self.source.mkdir()
        (self.source/'entry.py').write_text('pass\n')
        self.adapter = self.root/'adapter'; self.adapter.mkdir()
        (self.adapter/'stage.py').write_text('pass\n')
        self.constraints = self.root/'pins.xdc'; self.constraints.write_text('pins\n')
        self.compiler = self.root/'compiler.json'; p.write(self.compiler, {'rev': 'pin'})
        self.receipt = self.root/'receipt.json'; p.write(self.receipt, {'options': {'synthesis': 'explicit-registers', 'fixedElaboration': True, 'characterizationBackend': None, 'characterizationSeed': None}, 'tools': {}})
        self.log = self.root/'log'; self.log.write_text('compiler output\n')
        self.out = self.root/'out'

    def publish(self):
        p.publish(self.native, self.out, self.receipt, self.source, self.constraints, self.compiler, self.adapter, self.log)

    def test_order_and_receipt(self):
        self.publish()
        self.assertEqual(json.loads((self.out/'rtl-files.json').read_text()), ['rtl/top/top.vhd'])
        m = json.loads((self.out/'stage-manifest.json').read_text())
        self.assertEqual(m['status'], 'succeeded')
        self.assertEqual(m['tools']['compilerIdentity'], {'rev': 'pin'})
        self.assertEqual(m['inputs']['source'], p.directory_identity(self.source))
        for a in m['artifacts']:
            self.assertEqual(a['sha256'], p.digest(self.out/a['path']))
        self.assertNotIn('stage-manifest.json', [a['path'] for a in m['artifacts']])

    def test_reject_unexpected_script(self):
        with (self.native/'top/top_yosys.ys').open('a') as f: f.write('shell\n')
        with self.assertRaises(ValueError): self.publish()
        self.assertFalse(self.out.exists())

    def test_reject_duplicate_inventory(self):
        (self.native/'vhdl_files.txt').write_text('top/top.vhd\ntop/top.vhd\n')
        with self.assertRaises(ValueError): self.publish()
        self.assertFalse(self.out.exists())

    def test_reject_executable_clock_statement(self):
        (self.native/'clocks.py').write_text('import os\n')
        with self.assertRaises(ValueError): self.publish()
        self.assertFalse(self.out.exists())

    def test_auto_requires_characterization(self):
        p.write(self.receipt, {'options': {'synthesis': 'auto-pipelined', 'fixedElaboration': False, 'characterizationBackend': 'openxc7', 'characterizationSeed': 1}, 'tools': {}})
        with self.assertRaises(ValueError): self.publish()
        self.assertFalse(self.out.exists())
        report = self.native/'reports/top/sweep_history.json'
        report.parent.mkdir(parents=True)
        p.write(report, {'build_complete': True})
        self.publish()
        self.assertTrue((self.out/'reports/top/sweep_history.json').is_file())

    def test_explicit_registers_characterization(self):
        p.write(self.receipt, {'options': {'synthesis': 'explicit-registers',
                'fixedElaboration': False, 'characterizationBackend': 'openxc7',
                'characterizationSeed': 1}, 'tools': {}})
        with self.assertRaises(ValueError): self.publish()
        self.assertFalse(self.out.exists())
        report = self.native/'reports/top/sweep_history.json'
        report.parent.mkdir(parents=True)
        p.write(report, {'build_complete': False})
        with self.assertRaises(ValueError): self.publish()
        p.write(report, {'build_complete': True, 'mains': {'blink': {'iterations': [{'action': 'comb'}]}}})
        self.publish()
        self.assertTrue((self.out/'reports/top/sweep_history.json').is_file())
        self.assertFalse(json.loads((self.out/'stage-manifest.json').read_text())['options']['fixedElaboration'])

    def test_reject_fixed_auto(self):
        p.write(self.receipt, {'options': {'synthesis': 'auto-pipelined',
                'fixedElaboration': True, 'characterizationBackend': None,
                'characterizationSeed': None}, 'tools': {}})
        with self.assertRaises(ValueError): self.publish()
        self.assertFalse(self.out.exists())

    def test_fixed_rejects_sweep(self):
        report = self.native/'reports/top/sweep_history.json'
        report.parent.mkdir(parents=True)
        p.write(report, {'build_complete': True})
        with self.assertRaises(ValueError): self.publish()


if __name__ == '__main__': unittest.main()
