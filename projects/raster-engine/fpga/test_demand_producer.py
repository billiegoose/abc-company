"""End-to-end raw scene -> Y -> mixed X -> indexed pixels and cycle budgets."""
import json
from pathlib import Path
import random
import subprocess
import unittest

from fpga.test_hardware import AVAILABLE, HardwareTests as _Base
from fpga.demand import Program, TextRenderer, execute
from fpga.demand_compile import compile_scene
from fpga.font_v2 import load_font
from fpga.test_demand_compile import scene

if AVAILABLE:
    import pypeline as p
    from fpga.demand_y import y_upload_t
    from fpga.demand_producer import make_demand_producer
    from fpga.scene_font import font_config


class DemandProducerHardwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not AVAILABLE:
            raise unittest.SkipTest('requires pinned native runtime')

    def setUp(self):
        _Base.setUp(self)

    def check(self, spec, rows, stalls=False, budget=None):
        image = compile_scene(spec)
        producer = make_demand_producer(image)
        font = load_font()
        config = font_config(font)
        upload = p.sim_zero(y_upload_t)
        program = Program(spec)
        timings = {}
        for row in rows:
            program.advance(row)
            expected = execute(program.instructions(), TextRenderer(program.buffers, font))
            data = a = b = 0
            pixels, held = [], None
            rng = random.Random(row)
            for cycle in range(30000):
                take = int(not stalls or rng.randrange(4) != 0)
                out = p.sim_call(producer, row, len(image.edges), upload, config,
                                 1, data, a, b, int(cycle == 0), 0, take)
                address = int(out.text_address)
                data = image.codepoints[address] if address < len(image.codepoints) else 0
                a = font.payload[int(out.font_address_a)]
                b = font.payload[int(out.font_address_b)]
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
        self.check(scene(texts, shapes, {'a': 'AVAVAV\nB', 'b': 'A A'}),
                   [0, 2, 3, 6, 36, 72], stalls=True)

    def test_amber_representative_rows_meet_the_scanline_budget(self):
        root = Path(__file__).resolve().parents[1]
        script = 'import {compileScene} from "./scene-model.js"; console.log(JSON.stringify(compileScene(await Bun.file("scenes/amber-components.json").json())))'
        # The native environment need not contain Bun: a saved JSON fixture is
        # supplied by the host runner before this representative check.
        fixture = root/'fpga/build/demand-amber-compiled.json'
        if fixture.is_file():
            spec = json.loads(fixture.read_text())
        else:
            spec = json.loads(subprocess.check_output(['bun', '-e', script], cwd=root, text=True))
        self.check(spec, [0, 19, 49, 69, 126, 160, 170, 172, 215, 525, 632, 686, 1079], budget=2200)
