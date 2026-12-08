"""Exercise the real host validator on evaluated recipe JSON, without adapters."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

WORKSPACE = Path(sys.argv.pop(1)).resolve()
PROJECTION = json.loads(Path(sys.argv.pop(1)).read_text())
sys.path.insert(0, str(WORKSPACE / 'tools/fpgatool'))
import recipes


def validate(data, target_id, workspace=WORKSPACE):
    owner, name = target_id.split('/')
    root = workspace / ('tools/fpgatool' if owner == 'fpgatool' else f'projects/{owner}')
    path = root / ('targets' if owner == 'fpgatool' else 'fpga-targets') / name / 'target.toml'
    return recipes.validate_recipe(data, path, workspace, owner, name, root)


class TargetModules(unittest.TestCase):
    def test_projection_matches_discovery(self):
        registry = recipes.discover_recipes(WORKSPACE)
        with patch('subprocess.run') as execute:
            for target_id, data in PROJECTION.items():
                with self.subTest(target=target_id):
                    self.assertEqual(validate(data, target_id), registry.resolve(target_id))
            execute.assert_not_called()

    def test_exact_legacy_fields(self):
        expected_ids = {
            "fpgatool/" + name for name in (
                "blink", "blink-vivado", "led-chaser", "uart-echo", "mouse-demo",
                "kitchen-sink-demo", "fault-reporter-demo", "pypeline-parity-auto",
                "pypeline-parity-auto-vivado", "pypeline-parity-registers",
                "pypeline-parity-registers-vivado", "uart-text-capture",
            )
        } | {"raster-engine/runtime"}
        self.assertEqual(set(PROJECTION), expected_ids)
        registry = recipes.discover_recipes(WORKSPACE)
        for target_id in sorted(expected_ids):
            with self.subTest(target=target_id):
                legacy = tomllib.loads(registry.resolve(target_id).path.read_text())
                self.assertEqual(PROJECTION[target_id], legacy)
        print(f"Exact legacy fields: {len(expected_ids)} targets (11 migrated, 2 schema fixtures)")

    def test_parity_gates_and_monolithic_selection(self):
        for mode, synthesis in (("auto", "auto-pipelined"), ("registers", "explicit-registers")):
            for suffix, backend in (("", "fpgatool-openxc7"), ("-vivado", "fpgatool-vivado")):
                target_id = f"fpgatool/pypeline-parity-{mode}{suffix}"
                with self.subTest(target=target_id):
                    raw = PROJECTION[target_id]
                    impl = validate(raw, target_id).implementation
                    self.assertEqual(raw["backend"], backend)
                    self.assertEqual(impl.verify, f"parity-{mode}")
                    self.assertEqual(impl.synthesis, synthesis)
                    self.assertEqual(raw["qualification"]["fixtures"], ["tools/fpgatool/toolchain/tests/pypeline-parity/check.vhd"])
                    self.assertEqual(set(raw["implementation"]), {"synthesis", "bitstream", "verify"})
        kitchen = PROJECTION["fpgatool/kitchen-sink-demo"]
        self.assertEqual(kitchen["design"]["entry"], "tools/fpgatool/examples/kitchen_sink_demo.py")
        self.assertEqual(kitchen["acceptance"]["clocks"], {"board": 100.0, "pixel": 148.5})
        self.assertEqual(kitchen.get("aliases", []), [])

    def test_shared_semantic_rejections(self):
        blink = 'fpgatool/blink'
        raster = 'raster-engine/runtime'
        vivado = 'fpgatool/blink-vivado'
        cases = [
            (blink, lambda d: d.update(id='fpgatool/other')),
            (blink, lambda d: d['acceptance'].update(clocks={})),
            (blink, lambda d: d['acceptance'].update(clocks={'board': True})),
            (blink, lambda d: d['design'].update(entry='../escape.py')),
            (blink, lambda d: d['implementation'].update(fixed_elaboration=True)),
            (blink, lambda d: d['implementation'].update(transforms=['buffer-bram-inputs'])),
            (vivado, lambda d: d['implementation'].update(buffer_parity=False)),
            (raster, lambda d: d['implementation'].update(buffer_parity=False)),
            (raster, lambda d: d['implementation'].update(transforms=['normalize-xc7'])),
            (raster, lambda d: d['acceptance']['clocks'].pop('jtag_drck')),
            (raster, lambda d: d['physical']['tests'][1]['operations'][0].update(start=0)),
            (raster, lambda d: d['design']['prepare'].update(trusted=True)),
        ]
        for index, (target_id, mutate) in enumerate(cases):
            with self.subTest(target=target_id, case=index):
                data = copy.deepcopy(PROJECTION[target_id])
                mutate(data)
                with self.assertRaises(recipes.RecipeError):
                    validate(data, target_id)

    def test_preparation_and_physical_are_data_only(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp).resolve()
            board = workspace / 'tools/fpgatool/boards/basys3.toml'
            board.parent.mkdir(parents=True)
            board.write_bytes((WORKSPACE / 'tools/fpgatool/boards/basys3.toml').read_bytes())
            script = board.parent.parent / 'prepare.py'
            marker = workspace / 'executed'
            script.write_text(f'from pathlib import Path\nPath({str(marker)!r}).touch()\n')
            data = copy.deepcopy(PROJECTION['fpgatool/blink'])
            data['design'] = {'inputs': ['tools/fpgatool/prepare.py'], 'prepare': {
                'script': 'tools/fpgatool/prepare.py', 'generated_entry': 'staged/top.py'}}
            data['qualification'] = {'checks': []}
            with patch('subprocess.run') as execute:
                result = validate(data, 'fpgatool/blink', workspace)
                self.assertEqual(result.preparation.script, script)
                self.assertTrue(result.physical_tests)
                execute.assert_not_called()
            self.assertFalse(marker.exists())


if __name__ == '__main__':
    unittest.main()
