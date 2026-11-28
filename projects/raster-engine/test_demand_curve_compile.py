"""Admission tests for original Amber Components corner geometry."""
from copy import deepcopy
from pathlib import Path
import unittest

from fpga.demand_curve_compile import compile_curve_scene
from fpga.font_v2 import load_font
from scripts.analyze_x_programs import compile_scene


class CurveSceneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.font = load_font()
        cls.scene = compile_scene(Path(__file__).with_name('scenes')/'amber-components.json')

    def test_original_scene_fits_and_replays_every_row(self):
        original = deepcopy(self.scene)
        compiled = compile_curve_scene(self.scene, self.font)
        self.assertEqual(self.scene, original)
        self.assertEqual(compiled.radii, (1, 2, 4, 5, 6, 7, 8, 11, 13, 15, 17, 18))
        self.assertEqual(compiled.pair_count, 16)
        self.assertEqual(len(compiled.entrants), 274)
        self.assertEqual(compiled.peak_pending, 8)
        self.assertEqual(compiled.max_left_step, 3)
        self.assertEqual(compiled.geometry_clocks, 359)

    def test_unaddressable_radii_are_rejected(self):
        scene = dict(self.scene, shapes=[
            dict(x=10, y=10, w=100, h=100, layer=1, radius=32),
        ])
        with self.assertRaisesRegex(ValueError, 'through 31 pixels'):
            compile_curve_scene(scene, self.font)
