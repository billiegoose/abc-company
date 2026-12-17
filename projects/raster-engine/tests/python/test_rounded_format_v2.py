"""Host admission and wire-format regressions for RDC2."""
from hashlib import sha256
from pathlib import Path
import struct
import unittest

from fpga.demand_curve_compile import compile_curve_scene
from fpga.demand_curve_layout import RDC2_CURVES
from fpga.font_v2 import load_font
from fpga.rounded_format import compile_rounded_scene, CURVES_OFFSET, RDC2_CODEPOINTS_OFFSET
from scripts.analyze_x_programs import compile_scene


class RoundedFormatV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.font = load_font()
        cls.scenes = {name: dict(compile_scene((Path(__file__).resolve().parents[2]/'testdata'/'qualified-scenes')/(name+'.json')),
                                 width=1920, height=1080)
                      for name in ('amber-components', 'paint', 'breakout')}

    def test_qualified_rdc1_bytes_unchanged(self):
        data = compile_rounded_scene(self.scenes['amber-components'], self.font).to_bytes()
        self.assertEqual(len(data), 7868)
        self.assertEqual(sha256(data).hexdigest(), '14966992a45ef2dd8eb7a8c32cb86d0af31d2384ea5a74b78d92088c4df705d1')

    def test_expanded_scenes(self):
        for name, peak, clocks, movement in [('amber-components', 8, 366, 3),
                                             ('paint', 9, 240, 5), ('breakout', 4, 247, 2)]:
            with self.subTest(scene=name):
                scene = self.scenes[name]
                geometry = compile_curve_scene(scene, self.font, left_step=8, layout=RDC2_CURVES)
                self.assertEqual((geometry.peak_pending, geometry.geometry_clocks, max(geometry.deltas)),
                                 (peak, clocks, movement))
                image = compile_rounded_scene(scene, self.font, version=2)
                self.assertEqual(image.entrants, geometry.entrants)
                data = image.to_bytes()
                magic, dims, reserved, ne, nt, nc, checksum, length, font = struct.unpack_from('<9I', data)
                self.assertEqual(data[:4], b'RDC2')
                self.assertEqual((dims, reserved, ne, nt, nc, font),
                                 (1920 | 1080 << 16, 0, len(image.entrants), len(image.texts), len(image.codepoints), image.font_layout))
                self.assertEqual(length, len(data))
                self.assertEqual(length, RDC2_CODEPOINTS_OFFSET + 4*nc)
                self.assertEqual(checksum, (font + ne + nt + nc + sum(data[0x100:])) & 0xffffffff)
                self.assertEqual(data[CURVES_OFFSET:RDC2_CODEPOINTS_OFFSET], bytes(geometry.deltas).ljust(4096, b'\0'))
                self.assertEqual(struct.unpack_from(f'<{nc}I', data, RDC2_CODEPOINTS_OFFSET), image.codepoints)

    def test_paint_remains_rejected_by_legacy_rdc1(self):
        with self.assertRaisesRegex(ValueError, 'through 31 pixels'):
            compile_rounded_scene(self.scenes['paint'], self.font)

    def test_radius_boundary(self):
        base = dict(self.scenes['amber-components'], texts=[], shapes=[])
        base.pop('precomputedCurves', None)
        for radius in (0, 31, 32, 42, 126, 127):
            with self.subTest(radius=radius):
                scene = dict(base, shapes=[dict(x=10, y=10, w=300, h=300, layer=1, radius=radius)])
                result = compile_curve_scene(scene, self.font, left_step=8, layout=RDC2_CURVES)
                self.assertEqual(result.radii, (radius,) if radius else ())
                self.assertLessEqual(max(result.deltas), 8)
        scene = dict(base, shapes=[dict(x=10, y=10, w=300, h=300, layer=1, radius=128)])
        with self.assertRaisesRegex(ValueError, 'through 127 pixels'):
            compile_rounded_scene(scene, self.font, version=2)

    def test_unsupported_version(self):
        with self.assertRaisesRegex(ValueError, 'Unsupported'):
            compile_rounded_scene(self.scenes['paint'], self.font, version=3)

    def test_backend_defaults_to_rdc2_and_explicit_legacy_export_is_identical(self):
        from tempfile import TemporaryDirectory
        from compiler.backend import export
        with TemporaryDirectory() as directory:
            current = export(self.scenes['paint'], directory, font=self.font)
            self.assertEqual(current['version'], 2)
            self.assertEqual(sha256(Path(current['path']).read_bytes()).hexdigest(),
                             'f3ca1cf4800a904d0a47aa0a8d9cb8337063a0a6889f4a0527af4b16e213ec51')
            legacy = export(self.scenes['amber-components'], directory, font=self.font, version=1)
            self.assertEqual(legacy['version'], 1)
            self.assertEqual(sha256(Path(legacy['path']).read_bytes()).hexdigest(),
                             '14966992a45ef2dd8eb7a8c32cb86d0af31d2384ea5a74b78d92088c4df705d1')
