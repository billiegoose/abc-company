"""Behavioral contract for mixed, demand-driven X programs."""
import unittest

from fpga.demand import Program, TextRenderer, execute


class Font:
    mapping = {ord('A'): 1, ord('B'): 2, ord(' '): 3}
    metadata = [3 << 26]*4
    rows = [[7]*32, [1 << (y % 3) for y in range(32)], [7]*32, [0]*32]
    spacing = 1

    def advance(self, left, right, spacing):
        return 4


def scene(texts=(), shapes=(), buffers=None, width=16):
    return dict(width=width, height=80, texts=list(texts), shapes=list(shapes),
                textBuffers={} if buffers is None else buffers)


def text(layer, pointer, x=0, y=0, w=8, h=40):
    return dict(x=x, y=y, w=w, h=h, layer=layer, buffer_ptr=pointer)


def solid(layer, x=0, y=0, w=16, h=80):
    return dict(x=x, y=y, w=w, h=h, layer=layer)


class DemandTests(unittest.TestCase):
    def render(self, spec, y=0):
        program = Program(spec)
        program.advance(y)
        renderer = TextRenderer(program.buffers, Font())
        return execute(program.instructions(), renderer), renderer, program

    def test_upper_text_holes_reveal_solid_never_lower_text(self):
        row, renderer, program = self.render(scene(
            [text(5, 'lower'), text(8, 'upper', w=4)], [solid(2)],
            {'lower': 'BB', 'upper': 'A'}))
        self.assertEqual(list(row[:8]), [8, 2, 2, 2, 5, 5, 5, 2])
        lower = next(n.key for n in program.active.values() if n.pointer == 'lower')
        self.assertTrue(all(x >= 4 for key, _, x in renderer.evaluations if key == lower))

    def test_spaces_and_blank_text_rows_still_own_the_span(self):
        spec = scene([text(5, 'lower'), text(8, 'upper')], [solid(2)],
                     {'lower': 'BB', 'upper': ' '})
        row, renderer, _ = self.render(spec)
        self.assertEqual(row, bytes([2])*16)
        self.assertEqual({key for key, _, _ in renderer.evaluations}, {2})
        row, renderer, _ = self.render(spec, y=32)
        self.assertEqual(row, bytes([2])*16)
        self.assertFalse(renderer.glyph_reads)

    def test_higher_solid_occludes_text_before_evaluation(self):
        row, renderer, _ = self.render(scene(
            [text(8, 'upper')], [solid(2), solid(9, x=0, w=4)], {'upper': 'BB'}))
        self.assertEqual(row[:8], bytes([9])*4+bytes([8])*3+bytes([2]))
        self.assertTrue(all(x >= 4 for _, _, x in renderer.evaluations))

    def test_disjoint_texts_share_the_renderer(self):
        row, renderer, _ = self.render(scene(
            [text(4, 'a', w=4), text(7, 'b', x=8, w=4)], [], {'a': 'A', 'b': 'B'}))
        self.assertEqual(row, bytes([4, 0, 0, 0, 0, 0, 0, 0, 7, 7, 7, 0, 0, 0, 0, 0]))
        self.assertEqual({key for key, _, _ in renderer.evaluations}, {0, 1})

    def test_y_advances_retained_text_then_end_text_deletes_it(self):
        program = Program(scene([text(8, 'a', y=2, h=3)], buffers={'a': 'A'}))
        self.assertEqual(program.advance(1), [])
        self.assertEqual(program.instructions()[0].op, 'SOLID')
        self.assertEqual(program.advance(2), [('ENTER', 0)])
        self.assertEqual(program.instructions()[0].node.row, 0)
        program.advance(4)
        self.assertEqual(program.instructions()[0].node.row, 2)
        self.assertEqual(program.advance(5), [('END_TEXT', 0)])
        self.assertFalse(program.active)
        self.assertTrue(all(ins.op == 'SOLID' for ins in program.instructions()))

    def test_x_retains_raw_pointer_row_layer_and_width(self):
        program = Program(scene([text(8, 'raw', w=12)], buffers={'raw': 'AB'}))
        program.advance(6)
        ins = program.instructions()[0]
        self.assertEqual((ins.op, ins.layer, ins.node.pointer, ins.node.row,
                          ins.right-ins.left), ('TEXT', 8, 'raw', 6, 12))
        self.assertEqual(program.buffers['raw'], 'AB')

    def test_same_layer_text_tie_uses_later_program_order(self):
        row, _, _ = self.render(scene([text(8, 'a'), text(8, 'b')],
                                      buffers={'a': 'A', 'b': 'B'}))
        self.assertEqual(row[:4], bytes([8, 8, 8, 0]))

    def test_single_line_ignores_newlines_and_never_wraps_at_later_y(self):
        spec = scene([text(8, 'a', x=-1, w=8, h=80)], buffers={'a': 'A\nB'})
        row, _, _ = self.render(spec, y=0)
        self.assertEqual(list(row[:8]), [0, 0, 0, 8, 8, 8, 0, 0])
        spec['textBuffers']['a'] = 'AB'
        self.assertEqual(self.render(spec, y=0)[0], row)
        row, renderer, _ = self.render(spec, y=36)
        self.assertEqual(row, bytes(16))
        self.assertFalse(renderer.glyph_reads)

    def test_clipping_keeps_later_kerning_overlap_inside_the_span(self):
        spec = scene([text(8, 'a', w=2)], buffers={'a': 'AB'})
        program = Program(spec)
        program.advance(0)
        font = Font()
        font.advance = lambda left, right, spacing: 1
        row = execute(program.instructions(), TextRenderer(program.buffers, font))
        self.assertEqual(row[:2], bytes([8, 8]))

    def test_missing_unicode_uses_font_fallback_and_snapshot_length(self):
        t = text(8, 'a')
        t['buffer_length'] = 4  # one complete emoji, followed by an excluded B
        row, _, _ = self.render(scene([t], buffers={'a': '😀B'}))
        self.assertEqual(row[:8], bytes([8, 8, 8, 0, 0, 0, 0, 0]))


if __name__ == '__main__':
    unittest.main()
