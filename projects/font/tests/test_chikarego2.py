"""Verify the imported artwork, RFV2 encoding and browser exports."""
import tempfile
import unittest
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

from import_chikarego2 import (ROOT, STEM, HEIGHT, SPACING, MISSING_ALIAS,
                              source_rows, generate)
from src.v2_tools import FontImage


class ChiKareGo2Tests(unittest.TestCase):
    def test_original_artwork_and_wire_format(self):
        source = source_rows()
        self.assertEqual(len(source), 175)
        self.assertEqual(set(source) - set(range(256)), {0x152, 0x20ac})
        binary = (ROOT/'exports'/f'{STEM}-v2.bin').read_bytes()
        self.assertEqual(len(binary), 4256)
        font = FontImage(binary)
        self.assertEqual(font.header[4], 3920)
        self.assertEqual(set(font.mapping), (set(source) & set(range(256))) | {32, 0x25a1})
        self.assertEqual(font.spacing, SPACING)
        for cp in set(source) & set(range(256)):
            with self.subTest(cp=cp):
                gid = font.mapping[cp]
                self.assertEqual(font.rows[gid], tuple(r >> 2 for r in source[cp]) + (0,)*(32-HEIGHT))
        self.assertEqual(font.rows[0], font.rows[font.mapping[0x25a1]])
        self.assertEqual(font.rows[font.mapping[32]], (0,)*32)

    def test_web_pixels_and_metrics_match_wire_format(self):
        wire = FontImage((ROOT/'exports'/f'{STEM}-v2.bin').read_bytes())
        for extension in ('ttf', 'woff2'):
            path = ROOT/'exports'/f'{STEM}.{extension}'
            with TTFont(path) as font:
                cmap = font.getBestCmap()
                self.assertEqual(set(cmap), set(wire.mapping) | {MISSING_ALIAS})
                self.assertEqual(font['name'].getDebugName(1), 'ChiKareGo2 RFV2')
                for cp, gid in wire.mapping.items():
                    self.assertEqual(font['hmtx'][cmap[cp]][0], wire.advance(gid, 0, SPACING)*64)
                self.assertEqual(cmap[MISSING_ALIAS], cmap[0x25a1])
                # Decode WOFF2 to SFNT for the native FreeType pixel check.
                with tempfile.TemporaryDirectory() as directory:
                    ttf = Path(directory)/'font.ttf'
                    font.flavor = None
                    font.recalcTimestamp = False
                    font.save(ttf)
                    face = ImageFont.truetype(str(ttf), HEIGHT)
                    for cp, gid in {**wire.mapping, MISSING_ALIAS: 0}.items():
                        with self.subTest(extension=extension, cp=cp):
                            image = Image.new('L', (32, 32))
                            ImageDraw.Draw(image).text((0, HEIGHT), chr(cp), font=face, anchor='ls', fill=255)
                            expected = bytes(255 if row & (1 << x) else 0 for row in wire.rows[gid] for x in range(32))
                            self.assertEqual(image.tobytes(), expected)
                            self.assertEqual(face.getlength(chr(cp)), wire.advance(gid, 0, SPACING))

    def test_reproducible_exports(self):
        with tempfile.TemporaryDirectory() as directory:
            generate(Path(directory))
            self.assertEqual(len(list(Path(directory).iterdir())), 5)
            for path in Path(directory).iterdir():
                self.assertEqual(path.read_bytes(), (ROOT/'exports'/path.name).read_bytes(), path.name)
