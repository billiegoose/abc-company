"""Span ownership and text lifetimes in the native, font-independent Y engine."""
import random
import unittest

from fpga.test_hardware import AVAILABLE, HardwareTests as _Base
from fpga.demand import Program
from fpga.demand_compile import compile_scene, reference_scene, unpack_text
from fpga.test_demand_compile import scene

if AVAILABLE:
    import pypeline as p
    from fpga.demand_y import make_demand_y, y_upload_t
    from fpga.demand_x import x_command_t, SOLID, TEXT, END, TEXT_LEAD


class DemandYHardwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not AVAILABLE:
            raise unittest.SkipTest('requires pinned native runtime')

    def setUp(self):
        _Base.setUp(self)

    def check(self, spec, rows, stalls=False):
        image = compile_scene(spec)
        reader = make_demand_y(image)
        upload = p.sim_zero(y_upload_t)
        model = Program(reference_scene(image))
        all_texts = sorted((n for events in model.events.values() for op, n in events
                            if op == 'ENTER' and n.text), key=lambda n: (n.layer, n.order))
        descriptors = {n.key: unpack_text(w) for n, w in zip(all_texts, image.texts)}
        rng = random.Random(85)
        for row in rows:
            model.advance(row)
            expected = []
            for ins in model.instructions():
                kw = dict(op=SOLID, length=ins.right-ins.left, layer=ins.layer,
                          background=0, text_start=0, text_end=0, text_width=0,
                          skip=0, row_y=0, paint_x=ins.left)
                if ins.op == 'TEXT':
                    n = ins.node
                    d = descriptors[n.key]
                    kw.update(op=TEXT, background=ins.background, text_start=d['first'],
                              text_end=d['end'], text_width=n.width, skip=ins.left-n.left,
                              row_y=n.row, issue_x=max(0, ins.left-TEXT_LEAD))
                expected.append(tuple(x_command_t(**kw)))
            expected.append(tuple(p.sim_zero(x_command_t)._replace(op=END)))
            p.sim_call(reader, row, len(image.edges), upload, 1, 0, 0)
            actual, held = [], None
            for cycle in range(10000):
                take = int(not stalls or rng.randrange(3) != 0)
                out = p.sim_call(reader, row, len(image.edges), upload, 0, 0, take)
                packet = tuple(int(v) for v in out.command)
                self.assertFalse(out.error)
                if held is not None:
                    self.assertTrue(out.valid)
                    self.assertEqual(packet, held)
                held = packet if out.valid and not take else None
                if out.valid and take:
                    actual.append(packet)
                if out.done:
                    self.assertEqual(actual, expected, f'row {row}')
                    break
            else:
                self.fail('Y engine did not finish')

    def test_ownership_coalescing_and_end_text_lifetime(self):
        texts = [dict(x=10, y=2, w=80, h=4, layer=8, buffer_ptr='a'),
                 dict(x=0, y=0, w=100, h=80, layer=5, buffer_ptr='b')]
        shapes = [dict(x=0, y=0, w=1920, h=1080, layer=2),
                  dict(x=30, y=0, w=20, h=1080, layer=9),
                  dict(x=15, y=0, w=5, h=1080, layer=1)]
        self.check(scene(texts, shapes, {'a': 'A', 'b': 'BB'}), [0, 2, 3, 6, 80], stalls=True)

    def test_negative_origins_and_direct_text_row_indices(self):
        t = dict(x=-7, y=-3, w=100, h=108, layer=8, buffer_ptr='a')
        self.check(scene([t], buffers={'a': 'AV\nB'}), [0, 32, 36, 72, 105])

    def test_same_layer_rectangles_reference_counts_and_text_ties(self):
        rects = [dict(x=x, y=0, w=20, h=4, layer=3) for x in (0, 5, 10)]
        texts = [dict(x=x, y=0, w=15, h=4, layer=8, buffer_ptr=str(x)) for x in (0, 7)]
        self.check(scene(texts, rects, {'0': 'A', '7': 'B'}), [0, 3, 4])

    def test_empty_scene_emits_background_and_end(self):
        self.check(scene(), [0, 1079])
