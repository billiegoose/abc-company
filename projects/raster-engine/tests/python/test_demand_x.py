"""Execute mixed raw-text X commands through one native RFV2 engine."""
import random
import unittest

from tests.python.test_hardware import AVAILABLE
from fpga.font_v2 import load_font
from fpga.demand import Program, TextRenderer, execute, snapshot

if AVAILABLE:
    import pypeline as p
    from fpga.demand_x import execute_x, x_command_t, SOLID, TEXT, END
    from fpga.scene_font import font_config


def text(layer, pointer, x=0, w=80):
    return dict(x=x, y=0, w=w, h=108, layer=layer, buffer_ptr=pointer)


class DemandXHardwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not AVAILABLE:
            raise unittest.SkipTest('requires pinned native runtime')

    def check(self, texts, buffers, *, shapes=(), y=13, width=96, stalls=False):
        p.sim_reset()
        font = load_font()
        config = font_config(font)
        program = Program(dict(width=width, height=1080, texts=texts,
                               shapes=list(shapes), textBuffers=buffers))
        program.advance(y)
        instructions = program.instructions()
        expected = execute(instructions, TextRenderer(buffers, font))
        codepoints, pointers = [], {}
        for key in buffers:
            first = len(codepoints)
            codepoints.extend(snapshot(buffers, key))
            pointers[str(key)] = (first, len(codepoints))
        commands = []
        for ins in instructions:
            kw = dict(op=SOLID, length=ins.right-ins.left, layer=ins.layer,
                      background=ins.background, text_start=0, text_end=0,
                      text_width=0, skip=0, row_y=0)
            if ins.op == 'TEXT':
                n = ins.node
                first, end = pointers[n.pointer]
                kw.update(op=TEXT, text_start=first, text_end=end,
                          text_width=n.width, skip=ins.left-n.left,
                          row_y=n.row)
            commands.append(x_command_t(**kw))
        commands.append(p.sim_zero(x_command_t)._replace(op=END))
        data = a = b = 0
        pointer = 0
        pixels, held = [], None
        rng = random.Random(37)
        for cycle in range(30000):
            command = commands[min(pointer, len(commands)-1)]
            take = int(not stalls or rng.randrange(4) != 0)
            out = p.sim_call(execute_x, command, int(cycle != 0 and pointer < len(commands)),
                             config, 1, data, a, b, width, int(cycle == 0), 0, take)
            address = int(out.text_address)
            data = codepoints[address] if address < len(codepoints) else 0
            a = font.payload[int(out.font_address_a)]
            b = font.payload[int(out.font_address_b)]
            if out.command_ready and cycle != 0:
                pointer += 1
            packet = tuple(int(getattr(out, n)) for n in ('x', 'count', 'bits', 'layer', 'background'))
            if held is not None:
                self.assertTrue(out.valid)
                self.assertEqual(packet, held)
            held = packet if out.valid and not take else None
            self.assertFalse(out.error, f'cycle {cycle}, command {pointer}')
            if out.valid and take:
                self.assertEqual(out.x, len(pixels))
                self.assertTrue(1 <= out.count <= 8)
                pixels.extend(int(out.layer if (int(out.bits) >> x) & 1 else out.background)
                              for x in range(int(out.count)))
            if out.done:
                self.assertEqual(bytearray(pixels), expected)
                return cycle
        self.fail(f'mixed X engine stalled: command={pointer}, pixels={len(pixels)}')

    def test_text_ownership_solid_occlusion_and_resuming_a_clipped_text(self):
        self.check([text(5, 'lower'), text(8, 'upper')],
                   {'lower': 'BBBBBBBB', 'upper': 'A A'},
                   shapes=[dict(x=0, y=0, w=96, h=108, layer=2),
                           dict(x=12, y=0, w=6, h=108, layer=9)])

    def test_disjoint_texts_and_backpressure(self):
        self.check([text(4, 'a', w=30), text(7, 'b', x=45, w=40)],
                   {'a': 'AV', 'b': '─★'}, stalls=True)

    def test_single_line_clipping_ignores_newlines_and_never_seeks(self):
        for y in (13, 31, 32, 36+13, 72+13):
            self.check([text(8, 'a', w=40)], {'a': 'AVAVAVAV\nWii B'}, y=y)

    def test_negative_origin_keeps_original_text_coordinates(self):
        self.check([text(8, 'a', x=-12)], {'a': 'Wii €A'})

    def test_row_after_end_of_text_is_transparent(self):
        self.check([text(8, 'a')], {'a': 'A'}, y=85)

    def test_solid_only_row_needs_no_text(self):
        self.check([], {}, shapes=[dict(x=7, y=0, w=17, h=108, layer=5)])

    def test_pending_command_cancels_and_invalid_span_never_emits(self):
        p.sim_reset()
        config = font_config(load_font())
        solid = p.sim_zero(x_command_t)._replace(op=SOLID, length=8, layer=5)
        overrun = solid._replace(length=9)

        def tick(command=solid, valid=0, start=0, cancel=0):
            return p.sim_call(execute_x, command, valid, config, 1,
                              0, 0, 0, 8, start, cancel, 1)

        tick(start=1)
        self.assertTrue(tick(overrun, valid=1).command_ready)
        self.assertFalse(tick(cancel=1).valid)
        for _ in range(4):
            out = tick()
            self.assertFalse(out.valid or out.error)

        tick(start=1)
        self.assertTrue(tick(overrun, valid=1).command_ready)
        outputs = [tick() for _ in range(5)]
        self.assertFalse(any(out.valid for out in outputs))
        self.assertTrue(any(out.error for out in outputs))

        tick(start=1)
        self.assertTrue(tick(solid, valid=1).command_ready)
        outputs = [tick() for _ in range(5)]
        packets = [out for out in outputs if out.valid]
        self.assertEqual([(int(out.x), int(out.count), int(out.background))
                          for out in packets], [(0, 8, 5)])
