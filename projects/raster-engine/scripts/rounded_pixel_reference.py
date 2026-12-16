"""Independent rounded geometry and RD03 text pixel oracle.

Evaluate direct circle spans, not the moving hardware's curve cache, lifetime
cursor, predecessor sorting or published bank. Resolve each interval by
coverage rather than reproducing the hardware compositor's overlap counters.
"""
from dataclasses import replace

from compiler.engine import canvas_size
from fpga.demand import Instruction, Node, TextRenderer, execute
from fpga.demand_compile import unpack_text
from fpga.font_v2 import load_scene_font
from scripts.analyze_endpoint_banks import solid_specs, visual_text, reference_endpoints


class RoundedPixelReference:
    def __init__(self, scene, font=None):
        self.width, self.height = canvas_size(scene)
        self.font = load_scene_font(scene) if font is None else font
        self.rects = tuple(solid_specs(scene))
        self.texts, self.codepoints, self.text_edges = visual_text(scene, self.font)
        self.descriptors = tuple(map(unpack_text, self.texts))
        buffers = {str(i): ''.join(chr(cp) for cp in self.codepoints[t['first']:t['end']])
                   for i, t in enumerate(self.descriptors)}
        self.renderer = TextRenderer(buffers, self.font)

    def endpoints(self, row):
        if not 0 <= row < self.height:
            raise ValueError('row outside reference viewport')
        return reference_endpoints(self.rects, self.text_edges, row, self.width, self.height)

    def instructions(self, row):
        starts, intervals = {}, []
        for e in self.endpoints(row):
            identity = e.key.rsplit(':', 1)[0]
            if e.delta == 1:
                assert identity not in starts
                starts[identity] = e
            else:
                first = starts.pop(identity)
                assert first.x < e.x and first.layer == e.layer
                assert first.op == e.op and first.shape == e.shape
                intervals.append((first.x, e.x, first))
        assert not starts
        boundaries = sorted({0, self.width} | {x for a,b,_ in intervals for x in (a,b)})
        result = []
        for left, right in zip(boundaries, boundaries[1:]):
            covering = [e for a,b,e in intervals if a <= left < b]
            background = max((e.layer for e in covering if e.op != 'TEXT'), default=0)
            text = max((e for e in covering if e.op == 'TEXT'),
                       key=lambda e: (e.layer,e.shape), default=None)
            if text is not None and text.layer > background:
                source = text.shape
                t = self.descriptors[source]
                node = Node(key=source, order=source, text=True, left=t['left'],
                            top=t['top'], width=t['width'], height=self.font.line_height,
                            layer=t['layer'], pointer=str(source), row=row-t['top'])
                ins = Instruction('TEXT',left,right,text.layer,background,node)
            else:
                ins = Instruction('SOLID',left,right,background)
            if result and replace(result[-1],left=left,right=right) == ins:
                result[-1] = replace(result[-1],right=right)
            else:
                result.append(ins)
        return result

    def render(self, row):
        # Keep reusable glyph/layout caches, but not an unbounded history of
        # every individual pixel evaluation across a complete frame.
        self.renderer.evaluations.clear()
        self.renderer.glyph_reads.clear()
        result = execute(self.instructions(row),self.renderer)
        assert len(result) == self.width
        return result
