"""Native-cell layout through RD03, RDC2 and both software pixel paths."""
import unittest
from fpga.font_v2 import load_scene_font, FontImage
from fpga.demand_compile import compile_scene, unpack_text, unpack_edge, decode_scene
from fpga.rounded_format import compile_rounded_scene
from fpga.demand_font36_image import pack_font
from fpga.demand_preview import rasterize
from scripts.rounded_pixel_reference import RoundedPixelReference
from compiler.binary_text import RFV2TextSource, normalize_text

FONTS = [('Anana-Regular-v2.bin',32),('Anana-Regular-Small-v2.bin',21),('ChiKareGo2-RFV2-v2.bin',16)]

class FontLineHeightTests(unittest.TestCase):
    def test_native_multiline_lifetimes_and_pixels(self):
        for name, height in FONTS:
            with self.subTest(font=name):
                scene = dict(font=name, width=1920, height=1080,
                    palette=['#000000']+['#ffffff']*63,
                    texts=[dict(id=1,x=5,y=7,w=100,h=3*height+5,layer=1,buffer_ptr=0)],
                    textBuffers={'0':'A\n\nA\nA'})
                font = load_scene_font(scene)
                self.assertEqual(font.line_height,height)
                self.assertLessEqual(len(pack_font(font).words),1024)
                self.assertTrue(all(not any(rows[height:]) for rows in font.rows))
                image=compile_scene(scene)
                self.assertEqual(decode_scene(image.to_bytes()),image)
                expected_tops=[7,7+2*height,7+3*height]
                self.assertEqual([unpack_text(w)['top'] for w in image.texts],expected_tops)
                self.assertEqual([(e['top'],e['bottom']) for e in map(unpack_edge,image.edges) if e['start']],[(7,7+height),(7+2*height,7+3*height),(7+3*height,7+3*height+5)])
                rounded=compile_rounded_scene(scene,version=2)
                self.assertEqual(rounded.texts,image.texts)
                self.assertEqual(rounded.font_layout,image.font_layout)
                reference=RoundedPixelReference(scene)
                source=RFV2TextSource(normalize_text(scene['texts'][0]),scene['textBuffers'],font)
                small_scene=dict(scene,width=120,height=7+4*height)
                preview=rasterize(small_scene)
                glyph=font.rows[font.mapping[ord('A')]]
                for y in range(small_scene['height']):
                    local=y-7
                    expected=0
                    if 0<=local<3*height+5 and local//height!=1:
                        expected=glyph[local%height]<<5
                    self.assertEqual(source.scanline_bits(y,1920),expected)
                    row=reference.render(y)
                    self.assertEqual(row[:120],bytes((expected>>x)&1 for x in range(120)))
                    self.assertEqual(preview['scanlines'][y]['row'],row[:120])

    def test_wrapping_and_vertical_clipping(self):
        for name,height in FONTS:
            with self.subTest(font=name):
                scene=dict(font=name,width=1920,height=1080,palette=['#000000']+['#ffffff']*63,
                           texts=[dict(x=0,y=-3,w=1,h=2*height,layer=1,buffer_ptr=0)],textBuffers={'0':'AAA'})
                font=load_scene_font(scene)
                gid=font.mapping[ord('A')]
                scene['texts'][0]['w']=(font.metadata[gid]>>26)&31
                image=compile_scene(scene)
                self.assertEqual([unpack_text(w)['top'] for w in image.texts],[-3,height-3])
                self.assertEqual([(e['top'],e['bottom']) for e in map(unpack_edge,image.edges) if e['start']],[(0,height-3),(height-3,2*height-3)])
                self.assertEqual(decode_scene(image.to_bytes()),image)

    def test_invalid_height_rejected(self):
        font=load_scene_font({})
        for height in (0,33,True,1):
            with self.assertRaises(ValueError):
                FontImage(font.binary,line_height=height)
