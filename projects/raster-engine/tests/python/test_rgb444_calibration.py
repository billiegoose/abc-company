"""Calibration fixtures must match the production digital stimulus exactly."""
import hashlib
import json
from pathlib import Path
import struct
import unittest
import zlib

from fpga.rounded_format import compile_rounded_scene
from fpga.font_v2 import load_scene_font
from scripts.analyze_x_programs import compile_scene
from scripts.generate_rgb444_calibration import artifacts
from scripts.rounded_pixel_reference import RoundedPixelReference

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT/'testdata/rgb444-calibration'


def decode_png(data):
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    pos, compressed = 8, bytearray()
    while pos < len(data):
        length, kind = struct.unpack_from('>I4s', data, pos)
        payload = data[pos+8:pos+8+length]
        assert zlib.crc32(kind+payload) == struct.unpack_from('>I', data, pos+8+length)[0]
        if kind == b'IHDR':
            assert struct.unpack('>IIBBBBB', payload) == (1920,1080,8,2,0,0,0)
        if kind == b'IDAT':
            compressed.extend(payload)
        pos += length+12
    raw = zlib.decompress(compressed)
    stride = 1920*3+1
    assert len(raw) == stride*1080
    rows = [raw[i:i+stride] for i in range(0,len(raw),stride)]
    assert all(row[0] == 0 for row in rows)
    return [row[1:] for row in rows]


class RGB444CalibrationTests(unittest.TestCase):
    def test_reproducible_artifacts(self):
        for path, content in artifacts():
            with self.subTest(path=path):
                self.assertEqual((ROOT/path).read_bytes(), content)

    def test_coverage_and_independent_holdout(self):
        manifest = json.loads((DATA/'manifest.json').read_text())
        pages = manifest['pages']
        self.assertEqual([p['index'] for p in pages], list(range(1,7)))
        self.assertEqual(len({p['id'] for p in pages}), 6)
        fit = {tuple(p['rgb444']) for page in pages if page['role']=='fit' for p in page['patches']}
        holdout = [tuple(p['rgb444']) for page in pages if page['role']=='validation' for p in page['patches']]
        self.assertEqual(len(holdout), 32)
        self.assertEqual(len(set(holdout)), 32)
        self.assertFalse(fit.intersection(holdout))
        for channel, page in enumerate(pages[:4]):
            self.assertEqual([p['rgb444'] for p in page['patches']],
                             [[n if channel in (i,3) else 0 for i in range(3)] for n in range(16)])
        self.assertTrue({(15,15,0),(15,0,15),(0,15,15)} <= fit)
        intended = {tuple(p['intended_rgb8']) for p in pages[4]['patches']}
        self.assertTrue({(6,2,0),(5,1,0),(91,36,0),(221,88,0),(255,52,0)} <= intended)

    def test_production_admission_and_every_reference_pixel(self):
        for page in json.loads((DATA/'manifest.json').read_text())['pages']:
            with self.subTest(page=page['id']):
                path = ROOT/page['scene']
                source = json.loads(path.read_text())
                self.assertLessEqual(len(source['layers']),64)
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),page['scene_sha256'])
                compiled = compile_scene(path)
                font = load_scene_font(compiled)
                image = compile_rounded_scene(compiled,font,version=2)
                self.assertEqual(image.to_bytes()[:4],b'RDC2')
                reference = RoundedPixelReference(compiled,font)
                palette = [bytes(17*((code>>shift)&15) for shift in (8,4,0)) for code in image.palette]
                png = (DATA/page['reference']).read_bytes()
                self.assertEqual(hashlib.sha256(png).hexdigest(),page['reference_sha256'])
                rows = decode_png(png)
                for y,row in enumerate(rows):
                    expected = b''.join(palette[i.layer]*(i.right-i.left) for i in reference.instructions(y))
                    self.assertEqual(row,expected,f'row {y}')
                shapes = {s['id']:s for s in compiled['shapes']}
                for feature in page['registration']+page['patches']:
                    shape = shapes[feature['shape_id']]
                    self.assertEqual([shape[k] for k in ('x','y','w','h')],feature['rect'])
                    if 'sample_rect' in feature:
                        x,y,w,h = feature['rect']
                        sx,sy,sw,sh = feature['sample_rect']
                        self.assertTrue(x<sx<sx+sw<x+w and y<sy<sy+sh<y+h)
                        self.assertEqual(feature['role'],page['role'])
                        code = feature['rgb444']
                        self.assertEqual(code,[v>>4 for v in feature['intended_rgb8']])
                        self.assertEqual(image.palette[shape['layer']],code[0]*256+code[1]*16+code[2])
                        self.assertEqual(feature['reference_rgb8'],[17*n for n in code])
                        sample = bytes(feature['reference_rgb8'])*sw
                        for row in rows[sy:sy+sh]:
                            self.assertEqual(row[3*sx:3*(sx+sw)],sample)
                    else:
                        self.assertEqual(compiled['palette'][shape['layer']],feature['color'])
