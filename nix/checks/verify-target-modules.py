"""Exercise the real host validator on evaluated recipe JSON, without adapters."""
import copy
from functools import partial
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

WORKSPACE = Path(sys.argv.pop(1)).resolve()
PROJECTION = json.loads(Path(sys.argv.pop(1)).read_text())
BOARDS = json.loads(Path(sys.argv.pop(1)).read_text())
sys.path.insert(0, str(WORKSPACE / 'platform/fpgatool'))
import recipes
import nix_targets
from python_source_closure import render_nix_inputs, source_paths
from generate_inputs import SHARED_IMPORT_ROOTS

render_nix_inputs = partial(render_nix_inputs, import_roots=SHARED_IMPORT_ROOTS)
source_paths = partial(source_paths, import_roots=SHARED_IMPORT_ROOTS)


def validate(data, target_id, workspace=WORKSPACE):
    owner, name = target_id.rsplit('/', 1)
    root = workspace / ('platform/fpgatool' if owner in ('fpgatool', 'examples', 'tests/regression-suite') else f'projects/{owner}')
    path = nix_targets.registration_path(workspace, owner, name)
    return recipes.validate_recipe(data, path, workspace, owner, name, root, BOARDS)


class TargetModules(unittest.TestCase):
    def test_live_registration_coverage_and_validation(self):
        from build_manifest import digest
        # The explicit registry is authoritative; each ID has a canonical
        # authored module. Shared parameterized modules are not registrations.
        expected_ids = set(PROJECTION)
        self.assertEqual(len(expected_ids), 21)
        self.assertFalse(list(WORKSPACE.glob('platform/fpgatool/targets/*/target.nix')))
        self.assertFalse(list(WORKSPACE.glob('projects/*/fpga-targets/*/target.nix')))
        for target_id in expected_ids:
            path = nix_targets.registration_path(WORKSPACE, *target_id.rsplit('/', 1))
            self.assertTrue(path.is_file() and path.resolve() == path, target_id)
        with patch('subprocess.run') as execute:
            registry = nix_targets.validate_projection(WORKSPACE, PROJECTION, BOARDS)
            for target_id, data in PROJECTION.items():
                with self.subTest(target=target_id):
                    live = registry.resolve(target_id)
                    self.assertEqual(live, replace(validate(data, target_id), projection_sha256=digest(data)))
            execute.assert_not_called()
        print(f'Validated {len(expected_ids)} live Nix registrations')

    def test_blink_exact_static_import_closure(self):
        design = PROJECTION['examples/blink']['design']
        self.assertEqual(design, PROJECTION['examples/blink-vivado']['design'])
        entry = Path(design['entry'])
        generated = WORKSPACE / 'nix/targets/examples/blink/_inputs.nix'
        self.assertEqual(generated.read_text(), render_nix_inputs(
            WORKSPACE, entry, external=('pypeline', 'fractions')),
            'Regenerate Blink inputs with platform/fpgatool/generate_inputs.py')
        self.assertEqual(design['inputs'], source_paths(
            WORKSPACE, entry, external=('pypeline', 'fractions')))

    def test_flash_exact_static_import_closures(self):
        from generate_inputs import GENERATED_TARGETS
        for variant in ('dspi-read', 'qspi-read', 'qspi-write', 'spi-read', 'spi-write'):
            with self.subTest(variant=variant):
                target = f'examples/flash-{variant}'
                design = PROJECTION[target]['design']
                path = nix_targets.registration_path(WORKSPACE, *target.rsplit('/', 1))
                self.assertEqual(path, WORKSPACE / 'nix/targets/examples/flash-memory' / variant / 'default.nix')
                external = dict(GENERATED_TARGETS)[path.relative_to(WORKSPACE).as_posix()]
                entry = Path(design['entry'])
                self.assertEqual(path.with_name('_inputs.nix').read_text(),
                                 render_nix_inputs(WORKSPACE, entry, external=external))
                self.assertEqual(design['inputs'], source_paths(WORKSPACE, entry, external=external))
                self.assertEqual(PROJECTION[target]['acceptance']['checks'], ['flash-pins'])
                self.assertEqual(PROJECTION[target]['implementation']['route']['seed'],
                                 2 if variant.startswith('qspi-') or variant.endswith('-write') else 1)
                self.assertEqual(PROJECTION[target]['physical']['tests'][0]['destructive'], variant.endswith('-write'))
                self.assertEqual(any(p.endswith('/flash_write_qualification_stimulus.py') for p in design['inputs']), variant.endswith('-write'))
                self.assertNotIn(f'fpgatool/flash-{variant}', PROJECTION)

    def test_vga_exact_static_import_closures(self):
        from generate_inputs import GENERATED_TARGETS
        for mode in ('480p', '600p', '720p', '1080p'):
            with self.subTest(mode=mode):
                target = f'examples/vga-{mode}-bars'
                design = PROJECTION[target]['design']
                path = nix_targets.registration_path(WORKSPACE, *target.rsplit('/', 1))
                self.assertEqual(path, WORKSPACE / 'nix/targets/examples/vga' / mode / 'default.nix')
                external = dict(GENERATED_TARGETS)[path.relative_to(WORKSPACE).as_posix()]
                entry = Path(design['entry'])
                self.assertEqual(path.with_name('_inputs.nix').read_text(),
                                 render_nix_inputs(WORKSPACE, entry, external=external))
                self.assertEqual(design['inputs'], source_paths(WORKSPACE, entry, external=external))
                self.assertEqual(any(p.endswith('/hardware/xilinx7_clock.py') for p in design['inputs']), mode != '480p')
                self.assertNotIn(f'fpgatool/vga-{mode}-bars', PROJECTION)

    def test_uart_capture_exact_static_import_closure(self):
        from generate_inputs import GENERATED_TARGETS
        target = 'tests/uart-text-capture'
        design = PROJECTION[target]['design']
        path = nix_targets.registration_path(WORKSPACE, 'tests', 'uart-text-capture')
        external = dict(GENERATED_TARGETS)[path.relative_to(WORKSPACE).as_posix()]
        self.assertEqual(path.with_name('_inputs.nix').read_text(),
                         render_nix_inputs(WORKSPACE, design['entry'], external=external))
        entry = Path(design['entry'])
        self.assertEqual(design['inputs'], source_paths(WORKSPACE, entry, external=external))

    def test_peripheral_exact_static_import_closures(self):
        from generate_inputs import GENERATED_TARGETS
        for name in ('mouse-demo', 'uart-echo'):
            target = f'fpgatool/{name}'
            design = PROJECTION[target]['design']
            path = nix_targets.registration_path(WORKSPACE, 'fpgatool', name)
            external = dict(GENERATED_TARGETS)[path.relative_to(WORKSPACE).as_posix()]
            self.assertEqual(path.with_name('_inputs.nix').read_text(),
                             render_nix_inputs(WORKSPACE, design['entry'], external=external))
            self.assertEqual(PROJECTION[target]['acceptance']['checks'], ['standard-pins'])
            self.assertEqual(PROJECTION[target]['acceptance']['clocks'], {'board': 100.0})

    def test_video_contracts_and_font_retirement(self):
        for mode, clocks in (("480p", {"board": 100.0}),
                             ("600p", {"pixel": 40.0}),
                             ("720p", {"pixel": 74.25}),
                             ("1080p", {"pixel": 148.5})):
            with self.subTest(mode=mode):
                raw = PROJECTION[f"examples/vga-{mode}-bars"]
                self.assertEqual(raw["acceptance"]["clocks"], clocks)
                self.assertEqual(raw["implementation"]["synthesis"], "auto-pipelined")
                self.assertNotIn("route", raw["implementation"])
                self.assertEqual([(t["id"], t["kind"], t["destructive"])
                                  for t in raw["physical"]["tests"]],
                                 [("monitor-pattern", "vga", False)])
        for variant in ("binary", "aa", "rfv2", "rfv2-packed"):
            self.assertNotIn(f"fpgatool/uart-font-{variant}", PROJECTION)

    def test_raster_runtime_and_simulation_boundaries(self):
        raw = PROJECTION["raster-engine/runtime"]
        self.assertEqual(raw["aliases"], ["raster-engine"])
        self.assertEqual(raw["design"]["prepare"], {
            "script": "projects/raster-engine/fpga/staging.py",
            "generated_entry": "raster-engine-source/raster_rounded.py",
        })
        self.assertNotIn("entry", raw["design"])
        inputs = raw["design"]["inputs"]
        self.assertEqual(len(inputs), len(set(inputs)))
        self.assertIn(raw["design"]["prepare"]["script"], inputs)
        self.assertIn("projects/font/exports/Anana-Regular-v2.bin", inputs)
        self.assertIn("projects/raster-engine/scene-font-metrics.json", inputs)
        self.assertNotIn("hardware/boards/basys3/pins.xdc", inputs)
        for relative in inputs:
            path = WORKSPACE / relative
            self.assertTrue(path.is_file() and path.resolve() == path, relative)
            self.assertTrue(relative.startswith(("projects/raster-engine/", "projects/font/exports/", "projects/anana-i/anana_i/", "hardware/python/", "hardware/boards/basys3/python/")), relative)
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
        capture = PROJECTION["tests/uart-text-capture"]
        self.assertEqual(capture["kind"], "simulation")
        self.assertEqual(capture["backend"], "fpgatool-hdl")
        self.assertEqual(capture["qualification"]["checks"], ["uart-text-hdl-capture"])
        for data in PROJECTION.values():
            if data["kind"] == "simulation":
                self.assertTrue({"implementation", "acceptance", "physical"}.isdisjoint(data))

    def test_parity_gates_and_monolithic_selection(self):
        for mode, synthesis in (("auto", "auto-pipelined"), ("registers", "explicit-registers")):
            for suffix, backend in (("", "fpgatool-openxc7"), ("-vivado", "fpgatool-vivado")):
                target_id = f"tests/regression-suite/pypeline-parity-{mode}{suffix}"
                with self.subTest(target=target_id):
                    raw = PROJECTION[target_id]
                    recipe = validate(raw, target_id)
                    self.assertEqual(recipe.owner, "tests/regression-suite")
                    self.assertEqual(recipe.path, WORKSPACE / "nix/targets" / target_id / "default.nix")
                    self.assertNotIn(f"fpgatool/pypeline-parity-{mode}{suffix}", PROJECTION)
                    self.assertFalse(raw.get("aliases", []))
                    impl = recipe.implementation
                    self.assertEqual(raw["backend"], backend)
                    self.assertEqual(impl.verify, f"parity-{mode}")
                    self.assertEqual(raw["qualification"]["checks"], ["parity-exact-rtl"])
                    self.assertTrue(all(path.endswith(".py") for path in raw["design"]["inputs"]))
                    self.assertEqual(impl.synthesis, synthesis)
                    self.assertEqual(raw["qualification"]["fixtures"], ["toolchains/fpgatool/toolchain/tests/pypeline-parity/check.vhd"])
                    self.assertEqual(set(raw["implementation"]), {"synthesis", "bitstream", "verify"})
        self.assertNotIn("fpgatool/kitchen-sink-monolithic", PROJECTION)
        composed = PROJECTION["fpgatool/kitchen-sink-composed"]
        self.assertEqual(composed["design"]["machine"], "kitchen-sink-bars")
        self.assertIn("fpgatool/kitchen-sink-demo", composed["aliases"])
        self.assertNotIn("fpgatool/kitchen-sink-demo", PROJECTION)

    def test_shared_semantic_rejections(self):
        blink = 'examples/blink'
        raster = 'raster-engine/runtime'
        vivado = 'examples/blink-vivado'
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
            script = workspace / 'platform/fpgatool/prepare.py'
            script.parent.mkdir(parents=True)
            marker = workspace / 'executed'
            script.write_text(f'from pathlib import Path\nPath({str(marker)!r}).touch()\n')
            data = copy.deepcopy(PROJECTION['examples/blink'])
            data['design'] = {'inputs': ['platform/fpgatool/prepare.py'], 'prepare': {
                'script': 'platform/fpgatool/prepare.py', 'generated_entry': 'staged/top.py'}}
            data['qualification'] = {'checks': []}
            with patch('subprocess.run') as execute:
                result = validate(data, 'examples/blink', workspace)
                self.assertEqual(result.preparation.script, script)
                self.assertTrue(result.physical_tests)
                execute.assert_not_called()
            self.assertFalse(marker.exists())


if __name__ == '__main__':
    unittest.main()
