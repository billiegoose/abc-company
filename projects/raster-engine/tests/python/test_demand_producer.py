"""End-to-end raw scene -> Y -> mixed X -> indexed pixels and cycle budgets."""
import json
from pathlib import Path
import random
import subprocess
import unittest

from tests.python.test_hardware import AVAILABLE, HardwareTests as _Base
from fpga.demand import Program, TextRenderer, execute
from fpga.demand_compile import compile_scene, reference_scene
from fpga.font_v2 import load_font
from tests.python.test_demand_compile import scene

if AVAILABLE:
    import pypeline as p
    from fpga.demand_y import y_upload_t, bank_edge_response_t
    from fpga.endpoint_sort import pack_sort_key
    from fpga.demand_producer import make_demand_producer
    from fpga.demand_font36 import packed_probe_config
    from fpga.demand_font36_image import pack_font


class DemandProducerHardwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not AVAILABLE:
            raise unittest.SkipTest('requires pinned native runtime')

    def setUp(self):
        _Base.setUp(self)

    def check(self, spec, rows, stalls=False, budget=None, banked=False):
        image = compile_scene(spec)
        producer = make_demand_producer(image, packed=True, banked=banked)
        font = load_font()
        packed = pack_font(font)
        config = packed_probe_config(packed)
        words = packed.words + (0,) * (1024-len(packed.words))
        upload = p.sim_zero(y_upload_t)
        program = Program(reference_scene(image))
        timings = {}
        for row in rows:
            program.advance(row)
            expected = execute(program.instructions(), TextRenderer(program.buffers, font))
            data = a = b = 0
            keys = sorted(pack_sort_key(word,i) for i,word in enumerate(image.edges)
                          if ((word >> 25) & 2047) <= row < ((word >> 36) & 2047))
            addresses = []
            response = p.sim_zero(bank_edge_response_t)
            pixels, held = [], None
            rng = random.Random(row)
            for cycle in range(30000):
                take = int(not stalls or rng.randrange(4) != 0)
                if banked:
                    result = p.sim_call(producer, row, len(keys), upload, config,
                        1, data, a, b, int(cycle == 0), 0, take, 13, 17, response)
                    response = p.sim_zero(bank_edge_response_t)
                    if result.read:
                        address = int(result.address)
                        self.assertEqual(address, len(addresses))
                        self.assertLess(address, len(keys))
                        addresses.append(address)
                        response = bank_edge_response_t(valid=1, key=keys[address],
                            row=row, frame=13, generation=17)
                    out = result.pixels
                else:
                    out = p.sim_call(producer, row, len(image.edges), upload, config,
                                     1, data, a, b, int(cycle == 0), 0, take)
                address = int(out.text_address)
                data = image.codepoints[address] if address < len(image.codepoints) else 0
                if out.font_enable:
                    a = words[int(out.font_address_a)]
                    b = words[int(out.font_address_b)]
                self.assertFalse(out.error, f'row {row}, cycle {cycle}')
                packet = tuple(int(getattr(out, n)) for n in ('x', 'count', 'bits', 'layer', 'background'))
                if held is not None:
                    self.assertTrue(out.valid)
                    self.assertEqual(packet, held)
                held = packet if out.valid and not take else None
                if out.valid and take:
                    self.assertEqual(out.x, len(pixels))
                    pixels.extend(int(out.layer if (int(out.bits) >> x) & 1 else out.background)
                                  for x in range(int(out.count)))
                if out.done:
                    self.assertEqual(bytearray(pixels), expected, f'row {row}')
                    timings[row] = cycle
                    if banked:
                        self.assertEqual(len(addresses), len(keys))
                    if budget is not None:
                        self.assertLessEqual(cycle, budget, f'row {row} missed production budget')
                    break
            else:
                self.fail(f'producer stalled at row {row}, pixels={len(pixels)}')
        print('Demand producer cycles: '+json.dumps(timings, sort_keys=True), flush=True)
        return timings

    def test_overlapping_text_solid_occlusion_and_node_removal(self):
        texts = [dict(x=0, y=0, w=200, h=72, layer=5, buffer_ptr='a'),
                 dict(x=10, y=2, w=80, h=4, layer=8, buffer_ptr='b')]
        shapes = [dict(x=0, y=0, w=1920, h=1080, layer=2),
                  dict(x=30, y=0, w=20, h=1080, layer=9)]
        self.check(scene(texts, shapes, {'a': 'AVAVAV\t\nB', 'b': 'A A'}),
                   [0, 2, 3, 6, 36, 72], stalls=True)

    def test_amber_representative_rows_meet_the_scanline_budget(self):
        root = Path(__file__).resolve().parents[2]
        script = 'import {compileScene} from "./shared/scene-model.js"; console.log(JSON.stringify(compileScene(await Bun.file("testdata/qualified-scenes/amber-components.json").json())))'
        # The native environment need not contain Bun: a saved JSON fixture is
        # supplied by the host runner before this representative check.
        fixture = root/'fpga/build/demand-qualified-amber-compiled.json'
        if fixture.is_file():
            spec = json.loads(fixture.read_text())
        else:
            spec = json.loads(subprocess.check_output(['bun', '-e', script], cwd=root, text=True))
        self.check(spec, [0, 19, 49, 69, 126, 160, 170, 172, 215, 525, 632, 686, 1079], budget=2200)

    def test_dense_comma_angle_row_fits_the_scanline_budget(self):
        text = dict(x=0, y=0, w=1920, h=32, layer=8, buffer_ptr='a')
        self.check(scene([text], buffers={'a': ',<'*400}), [13], budget=2200)

    def test_banked_overlapping_text_solid_pixel_parity(self):
        texts = [dict(x=-7,y=-3,w=200,h=72,layer=5,buffer_ptr='a'),
                 dict(x=10,y=2,w=80,h=4,layer=8,buffer_ptr='b')]
        shapes = [dict(x=0,y=0,w=1920,h=1080,layer=2),
                  dict(x=30,y=0,w=20,h=1080,layer=9),
                  dict(x=10,y=0,w=40,h=80,layer=2)]
        self.check(scene(texts,shapes,{'a':'AVAVAV\t\nB','b':'A A'}),
            [0,2,3,6,36,72,80,1079],stalls=True,banked=True)

    def test_banked_dense_packed_text_row(self):
        text = dict(x=0,y=0,w=1920,h=32,layer=8,buffer_ptr='a')
        self.check(scene([text],buffers={'a':',<'*400}),[13],budget=1468,banked=True)

    def test_banked_empty_pixel_row(self):
        self.check(scene(),[0,1079],budget=1468,banked=True)

    def test_banked_distinct_boundary_pixel_budget(self):
        shapes=[dict(x=3*i+1,y=0,w=1,h=2,layer=1+i%63) for i in range(128)]
        self.check(scene(shapes=shapes),[0,1,2],budget=1468,banked=True)

    def test_banked_full_capacity_distinct_boundary_pixels(self):
        from fpga.demand_compile import pack_edge
        producer=make_demand_producer(packed=True,banked=True)
        font=load_font()
        packed=pack_font(font)
        config=packed_probe_config(packed)
        words=packed.words+(0,)*(1024-len(packed.words))
        upload=p.sim_zero(y_upload_t)
        intervals=[(3*i+1,3*i+2,1+i%63) for i in range(256)]
        keys=sorted(pack_sort_key(pack_edge(x,layer,start,0,0,0,1),2*i+side)
                    for i,(left,right,layer) in enumerate(intervals)
                    for side,(x,start) in enumerate(((left,1),(right,0))))
        expected=bytearray(1920)
        for left,right,layer in intervals:
            expected[left:right]=bytes([layer])*(right-left)
        response=p.sim_zero(bank_edge_response_t)
        a=b=0
        pixels=bytearray();addresses=[];packets=0
        for cycle in range(10000):
            result=p.sim_call(producer,0,len(keys),upload,config,1,0,a,b,int(cycle==0),0,1,1,1,response)
            response=p.sim_zero(bank_edge_response_t)
            if result.read:
                address=int(result.address)
                self.assertEqual(address,len(addresses))
                self.assertLess(address,512)
                addresses.append(address)
                response=bank_edge_response_t(valid=1,key=keys[address],row=0,frame=1,generation=1)
            out=result.pixels
            if out.font_enable:
                a=words[int(out.font_address_a)]
                b=words[int(out.font_address_b)]
            self.assertFalse(out.error,cycle)
            if out.valid:
                self.assertEqual(int(out.x),len(pixels))
                pixels.extend(int(out.layer if (int(out.bits)>>i)&1 else out.background)
                              for i in range(int(out.count)))
                packets+=1
            if out.done:
                break
        else:
            self.fail('full capacity producer timeout')
        self.assertEqual(len(addresses),512)
        self.assertEqual(pixels,expected)
        print(f'Full capacity distinct-boundary packed producer: clocks={cycle+1} packets={packets}',flush=True)
        # Deadline assessment is recorded separately: a functional test
        # must retain its result even if this stress scene is not admissible.
