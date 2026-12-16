"""Cross-check the independent rounded pixel oracle on square and curved rows."""
import unittest

from compiler.engine import initial_palette
from fpga.demand import Program, TextRenderer, execute
from fpga.demand_compile import compile_scene, reference_scene
from fpga.font_v2 import load_font
from tests.python.test_demand_compile import scene
from scripts.rounded_pixel_reference import RoundedPixelReference


class RoundedPixelReferenceTests(unittest.TestCase):
    def test_square_geometry_agrees_with_existing_rd03_reference(self):
        spec = scene(
            [dict(x=-7,y=-3,w=160,h=72,layer=5,buffer_ptr='a'),
             dict(x=10,y=2,w=80,h=4,layer=8,buffer_ptr='b')],
            [dict(x=0,y=0,w=1920,h=1080,layer=2),
             dict(x=30,y=0,w=20,h=80,layer=9),
             dict(x=15,y=3,w=100,h=60,layer=2)],
            {'a':'AVAV ─★\nB','b':'AB'})
        font = load_font()
        image = compile_scene(spec,font)
        model = Program(reference_scene(image))
        renderer = TextRenderer(model.buffers,font)
        oracle = RoundedPixelReference(spec,font)
        self.assertEqual((oracle.texts,oracle.codepoints),(image.texts,image.codepoints))
        for row in (0,2,3,5,6,29,32,36,60,72,80,1079):
            model.advance(row)
            self.assertEqual(oracle.render(row),execute(model.instructions(),renderer),row)

    def test_rounded_corners_and_layer_priority(self):
        spec = dict(width=64,height=32,palette=initial_palette(),shapes=[
            dict(x=0,y=0,w=64,h=32,layer=1),
            dict(x=4,y=2,w=20,h=20,radius=10,layer=3),
            dict(x=12,y=8,w=4,h=6,layer=5)])
        oracle = RoundedPixelReference(spec)
        self.assertEqual(oracle.render(0),bytes([1])*64)
        top = oracle.render(2)
        self.assertEqual(top[4],1)
        self.assertEqual(top[14],3)
        middle = oracle.render(11)
        self.assertEqual(middle[12:16],bytes([5])*4)
        self.assertEqual(middle[9],3)
        self.assertEqual(oracle.render(22),bytes([1])*64)
        self.assertEqual(oracle.render(2),top)
        with self.assertRaises(ValueError):
            oracle.render(32)
