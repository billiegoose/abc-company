"""Exercise the real host validator on evaluated recipe JSON, without adapters."""
import copy
from dataclasses import replace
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
import nix_targets
from python_source_closure import discover


def migrated_reference(raw):
    raw = copy.deepcopy(raw)
    if raw['id'] in ('fpgatool/blink', 'fpgatool/blink-vivado'):
        entry = Path(raw['design']['entry'])
        root = entry.parent
        raw['design']['inputs'] = [
            (root / name).as_posix() for name in discover(
                WORKSPACE / root, entry.name, external=('pypeline', 'fractions'))]
    if raw['id'] in ('fpgatool/uart-echo', 'fpgatool/kitchen-sink-monolithic'):
        inputs = raw['design']['inputs']
        index = inputs.index('tools/fpgatool/examples/hardware/uart.py')
        inputs[index:index+1] = ['tools/fpgatool/examples/hardware/' + name + '.py'
                                  for name in ('uart_mailbox', 'uart_rx', 'uart_tx')]
    if raw['id'] == 'fpgatool/led-chaser':
        raw['design'] = {'machine': 'user-io', 'inputs': [
            'flake.nix', 'flake.lock', 'nix', 'tools/fpgatool/examples/hardware',
            'tools/fpgatool/boards', 'tools/fpgatool/toolchain']}
        raw['implementation']['synthesis'] = 'explicit-registers'
        raw['qualification']['checks'] = ['user-io-linked']
    return raw


def validate(data, target_id, workspace=WORKSPACE):
    owner, name = target_id.split('/')
    root = workspace / ('tools/fpgatool' if owner == 'fpgatool' else f'projects/{owner}')
    path = root / ('targets' if owner == 'fpgatool' else 'fpga-targets') / name / 'target.toml'
    if path.with_suffix('.json').is_file():
        path = path.with_suffix('.json')
    return recipes.validate_recipe(data, path, workspace, owner, name, root)


class TargetModules(unittest.TestCase):
    def test_projection_matches_discovery(self):
        registry = recipes.discover_historical_recipes(WORKSPACE)
        with patch('subprocess.run') as execute:
            for target_id, data in PROJECTION.items():
                with self.subTest(target=target_id):
                    historical = registry.resolve(target_id)
                    raw = historical.path.read_text()
                    reference = migrated_reference(json.loads(raw) if historical.path.suffix == '.json' else tomllib.loads(raw))
                    expected = validate(reference, target_id)
                    self.assertEqual(validate(data, target_id), expected)
                    live = nix_targets.validate_projection(WORKSPACE, PROJECTION).resolve(target_id)
                    self.assertEqual(replace(live, path=historical.path, projection_sha256=None), expected)
            execute.assert_not_called()

    def test_exact_legacy_fields(self):
        registry = recipes.discover_historical_recipes(WORKSPACE)
        expected_ids = {recipe.id for recipe in registry.recipes}
        self.assertEqual(set(PROJECTION), expected_ids,
                         "Nix registry must cover every discovered target")
        for recipe in registry.recipes:
            with self.subTest(target=recipe.id):
                # Typed registration work may supply a generated JSON reference.
                raw = recipe.path.read_text()
                legacy = json.loads(raw) if recipe.path.suffix == '.json' else tomllib.loads(raw)
                self.assertEqual(PROJECTION[recipe.id], migrated_reference(legacy))
        print(f"Historical fields plus enumerated implementation changes: {len(expected_ids)} targets")

    def test_video_and_font_contracts(self):
        for mode, clocks in (("480p", {"board": 100.0}),
                             ("600p", {"pixel": 40.0}),
                             ("720p", {"pixel": 74.25}),
                             ("1080p", {"pixel": 148.5})):
            with self.subTest(mode=mode):
                raw = PROJECTION[f"fpgatool/vga-{mode}-bars"]
                self.assertEqual(raw["acceptance"]["clocks"], clocks)
                self.assertEqual(raw["implementation"]["synthesis"], "auto-pipelined")
                self.assertNotIn("route", raw["implementation"])
                self.assertEqual([(t["id"], t["kind"], t["destructive"])
                                  for t in raw["physical"]["tests"]],
                                 [("monitor-pattern", "vga", False)])
        for variant, seed, rfv2 in (("binary", 1, False), ("aa", 1, False),
                                    ("rfv2", 1, True), ("rfv2-packed", 2, True)):
            with self.subTest(variant=variant):
                raw = PROJECTION[f"fpgatool/uart-font-{variant}"]
                impl = raw["implementation"]
                self.assertEqual(impl["route"]["seed"], seed)
                self.assertEqual(impl["synthesis"], "explicit-registers")
                self.assertEqual(impl["timing_model"], "rfv2-corrected" if rfv2 else "pinned-default")
                clocks = {"pixel": 148.5}
                if rfv2:
                    clocks.update(jtag_drck=12.0, jtag_update=12.0)
                self.assertEqual(raw["acceptance"]["clocks"], clocks)
                self.assertEqual([(t["id"], t["kind"], t["destructive"])
                                  for t in raw["physical"]["tests"]],
                                 [("uart-stimulus", "automated", False),
                                  ("monitor-text", "vga", False)])
                self.assertEqual(raw["physical"]["tests"][0]["assertion"], "uart-font-stimulus")
                self.assertEqual("projects/font/exports/Anana-Regular-v2.bin" in raw["qualification"]["fixtures"], rfv2)

    def test_raster_runtime_and_simulation_boundaries(self):
        raw = PROJECTION["raster-engine/runtime"]
        self.assertEqual(raw["aliases"], ["raster-engine"])
        self.assertEqual(raw["design"]["prepare"], {
            "script": "projects/raster-engine/scripts/prepare_raster_engine.py",
            "generated_entry": "raster-engine-source/raster_rounded.py",
        })
        self.assertNotIn("entry", raw["design"])
        impl = raw["implementation"]
        self.assertEqual(impl["route"], {"seed": 4})
        self.assertEqual(impl["synthesis"], "explicit-registers")
        self.assertEqual(impl["timing_model"], "rfv2-corrected")
        self.assertIs(impl["fixed_elaboration"], True)
        self.assertIs(impl["buffer_parity"], True)
        self.assertEqual(impl["transforms"], ["pad-bram-data-lanes", "normalize-xc7", "buffer-bram-inputs"])
        self.assertEqual(impl["padding"], {
            "names": [".a_demand_fixed_banks", ".b_demand_fixed_banks", ".entry_demand_fixed_banks",
                      ".curve_rom_demand_fixed_banks", "demand_entrant_boot", ".v_cp0_rounded_top",
                      ".v_cp1_rounded_top", ".v_cp2_rounded_top"],
            "marked_names": ["moving_packet_memory"], "count": 11,
        })
        self.assertEqual(raw["acceptance"]["clocks"], {
            "clk_148p5": 148.5, "clk_74p25": 74.25, "jtag_drck": 12.0, "jtag_update": 12.0,
        })
        self.assertEqual(raw["acceptance"]["checks"], [
            "memory-pins", "bram-transform-projection", "bram-transform-retention"])
        cold, hot = raw["physical"]["tests"]
        self.assertEqual((cold["id"], cold["kind"], cold["destructive"]), ("cold-boot-display", "vga", False))
        self.assertEqual((hot["id"], hot["kind"], hot["destructive"]), ("live-asset-replacement", "vga", True))
        self.assertEqual([(op["kind"], op["start"], op["length"]) for op in hot["operations"]],
                         [("flash-write", 0x240000, 0x1c0000)])
        capture = PROJECTION["fpgatool/uart-text-capture"]
        self.assertEqual(capture["kind"], "simulation")
        self.assertEqual(capture["backend"], "fpgatool-hdl")
        self.assertEqual(capture["qualification"]["checks"], ["uart-text-hdl-capture"])
        for data in PROJECTION.values():
            if data["kind"] == "simulation":
                self.assertTrue({"implementation", "acceptance", "physical"}.isdisjoint(data))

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
        kitchen = PROJECTION["fpgatool/kitchen-sink-monolithic"]
        self.assertEqual(kitchen["design"]["entry"], "tools/fpgatool/examples/kitchen_sink_demo.py")
        self.assertEqual(kitchen["acceptance"]["clocks"], {"board": 100.0, "pixel": 148.5})
        self.assertEqual(kitchen.get("aliases", []), [])
        composed = PROJECTION["fpgatool/kitchen-sink-composed"]
        self.assertEqual(composed["design"]["machine"], "kitchen-sink-bars")
        self.assertIn("fpgatool/kitchen-sink-demo", composed["aliases"])
        self.assertNotIn("fpgatool/kitchen-sink-demo", PROJECTION)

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
