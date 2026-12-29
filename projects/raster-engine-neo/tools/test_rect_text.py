import sys
import unittest
import json
from pathlib import Path
from dataclasses import replace
from translate_scene import encode, lower, instructions, RECT, TEXT

class IRTests(unittest.TestCase):
    def test_fields(self):
        scene=dict(width=1920,height=1080,palette=['#000000','#ffffff'],shapes=[dict(id=1,x=-12,y=-32768,w=100,h=80,radius=[1,2,3,4],layer=1)],texts=[dict(id=i,x=0,y=0,w=100,h=80,layer=1,buffer_ptr='a') for i in (2,3)],textBuffers={'a':'héllo'})
        ir=encode(scene)
        self.assertEqual(len(ir.program),48)
        self.assertEqual(ir.program[:16].hex(),'04f4ff00806400500001200003400000')
        records=list(instructions(ir))
        self.assertEqual(records[0],(RECT,dict(x=-12,y=-32768,w=100,h=80,layer=1,radii=(1,2,3,4))))
        self.assertEqual(records[1][0],TEXT)
        self.assertEqual(records[1][1]['data'],'héllo'.encode())
        self.assertEqual(ir.text,'héllo'.encode())
        self.assertEqual(ir.program[16:32],ir.program[32:48])
        for bad in (ir.program[:-1],bytes([7])+ir.program[1:],ir.program[:15]+b'\x01'+ir.program[16:]):
            with self.assertRaises(ValueError): list(instructions(replace(ir,program=bad)))
        with self.assertRaises(ValueError): list(instructions(replace(ir,text=b'')))

    def test_scenes(self):
        for path in sorted((Path(__file__).resolve().parents[2]/'raster-engine/scenes').glob('*.json')):
            scene=json.loads(path.read_text()); ir=encode(scene)
            print(path.name, 'program',len(ir.program),'text',len(ir.text),'palette',len(ir.palette)*2,'fonts',ir.fonts,'total',len(ir.program)+len(ir.text)+len(ir.palette)*2)
            self.assertEqual(len(list(instructions(ir))),len(scene.get('shapes',[]))+len(scene.get('texts',[])))
            lower(ir)

if __name__=='__main__': unittest.main()
