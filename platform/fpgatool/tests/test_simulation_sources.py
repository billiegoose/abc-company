"""Development HDL source identity must not depend on simulation outputs."""
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import host_environment as tool
from simulation.nix import elaborate
from simulation.nix import source_files


class SimulationSourceTests(unittest.TestCase):
    def test_declared_project_library_is_selected_without_build_outputs(self):
        library = self.workspace/'projects/anana-i/anana_i'
        library.mkdir(parents=True)
        (library/'error_codes.py').write_text('NO_FAULT = 0\n')
        (library/'build').mkdir()
        (library/'build/generated.py').write_text('must not select\n')
        selected = source_files(self.entry, self.root/'examples', shared_roots=(library,))
        self.assertIn(library/'error_codes.py', selected)
        self.assertNotIn(library/'build/generated.py', selected)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = Path(self.tmp.name).resolve()
        self.root = self.workspace/'platform/fpgatool'
        self.entry = self.put('design.py', 'import local\n')
        self.put('local.py', 'value = 1\n')
        self.put('examples/hardware/shared.py', 'value = 2\n')
        self.receipt = self.workspace/'receipt'
        self.receipt.mkdir()
        (self.receipt/'developer.json').write_text(json.dumps({'host_outputs': {'output': {'path': '/fake/rtl'}}}))

    def put(self, name, text=''):
        path = self.root/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode())
        return path

    def snapshot(self, entry=None):
        # Read the actual Nix source-filter request, not a parallel test selector.
        with patch.object(tool, 'ROOT', self.root), \
                patch('nix_developer.build', return_value=self.receipt) as build:
            elaborate(entry or self.entry, SimpleNamespace(peak=123))
        args, kwargs = build.call_args
        self.assertEqual(args[:3], (self.workspace, '.#fpgaSimulation.x86_64-linux', 123))
        expression = kwargs['apply']
        encoded = expression.split('builtins.fromJSON ', 1)[1].split('; in (f', 1)[0]
        request = json.loads(json.loads(encoded))
        self.assertEqual(request['root'], str(self.workspace))
        paths = [Path(p) for p in request['paths']]
        self.assertEqual(paths, sorted(set(paths)))
        files = {p.relative_to(self.root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in paths if p.is_file()}
        return files, request['environment']

    def test_root_design_capture_and_receipts_do_not_invalidate_snapshot(self):
        before = self.snapshot()
        outputs = ['build/basys3/design/sim/capture.json',
                   'build/nix-developer/attempt/developer.json',
                   'build/nix-attempts/attempt/attempt.json',
                   'build/generated.py', 'build/generated.bin', 'out/log.txt',
                   '.fpgatool/cache/hdl-sim/inputs.json', '.cache/output.json',
                   'cache/generated.py', '.venv/lib/site-packages/module.py',
                   'venv/lib/module.py', 'env/lib/module.py',
                   'node_modules/package/data.json', '__pycache__/generated.py',
                   '.pytest_cache/data.json', 'examples/.cache/generated.py',
                   'capture.json', 'developer.json']
        for name in outputs:
            self.put(name, 'first generated output')
        self.put('local.pyc', b'bytecode')
        self.put('custom-environment/pyvenv.cfg', 'home = /python')
        self.put('custom-environment/lib/module.py', 'ignored')
        with (self.root/'build/generated.bin').open('wb') as large:
            large.truncate(257*1024**2)
        self.assertEqual(before, self.snapshot())
        for name in outputs:
            self.put(name, 'second generated output')
        self.assertEqual(before, self.snapshot())
        self.assertEqual(before, self.snapshot())
        self.put('local.py', 'value = 3\n')
        self.assertNotEqual(before, self.snapshot())

    def test_staged_raster_assets_and_imports_remain_inputs(self):
        prefix = 'build/raster-engine-source/attempt/'
        entry = self.put(prefix+'raster_capture.py', 'from fpga.capture import *\n')
        assets = {prefix+'fpga/capture.py': 'value = 1',
                  prefix+'fonts/Anana-Regular-v2.bin': b'font',
                  prefix+'scene-font-metrics.json': '{}',
                  prefix+'fpga/rounded-scene.bin': b'scene',
                  prefix+'fpga/sim-font-pair.bin': b'pair',
                  prefix+'fpga/scene.txt': 'scene text'}
        for name, data in assets.items():
            self.put(name, data)
        before = self.snapshot(entry)
        self.assertEqual(set(before[0]), set(assets) | {prefix+'raster_capture.py', 'examples/hardware/shared.py'})
        self.put(prefix+'build/capture.json', '{}')
        self.put('build/raster-engine-source/other/unrelated.py')
        self.assertEqual(before, self.snapshot(entry))
        for name in assets:
            self.put(name, 'changed source or asset')
            after = self.snapshot(entry)
            self.assertNotEqual(before, after, name)
            before = after
        with patch.dict('os.environ', {'FPGATOOL_FONT_RELOAD_CAPTURE': '1'}):
            self.assertNotEqual(before, self.snapshot(entry))

    def test_host_only_modules_are_not_design_inputs(self):
        before = self.snapshot()
        for name in ('fpgatool.py', 'applepie.py', 'build_guard.py',
                     'nix_execution.py', 'storage-policy.json', 'new_host_command.py',
                     'simulation/compiled.py', 'tests/test_new_command.py'):
            self.put(name, 'unrelated host implementation')
        self.assertEqual(before, self.snapshot())
        self.put('local.py', 'value = 42')
        self.assertNotEqual(before, self.snapshot())

    def test_large_inputs_and_symlinks(self):
        self.put('oversized.bin', b'x'*8192)
        self.assertIn('oversized.bin', self.snapshot()[0])
        (self.root/'oversized.bin').unlink()
        link = self.root/'linked.py'
        link.symlink_to(self.entry)
        with self.assertRaisesRegex(ValueError, 'symlink'):
            self.snapshot()
        link.unlink()
        link = self.root/'linked-package'
        link.symlink_to(self.root/'examples', target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'symlink'):
            self.snapshot()
        link.unlink()
        (self.root/'unrelated.woff2').symlink_to(self.entry)
        self.assertIn('design.py', self.snapshot()[0])
        # Ignored generated trees are neither traversed nor dereferenced.
        (self.root/'build').symlink_to(self.workspace, target_is_directory=True)
        self.assertIn('design.py', self.snapshot()[0])


if __name__ == '__main__':
    unittest.main()
