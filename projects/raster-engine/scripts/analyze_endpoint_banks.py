"""Shared endpoint geometry helpers for scene compilation and independent rendering.

The abandoned moving-endpoint bank simulator is archived separately. These
helpers intentionally remain independent of successor-bank hardware.
"""
from __future__ import annotations

from dataclasses import dataclass
from compiler.engine import canvas_size, normalize_rect, _span_for_rect
from fpga.demand import Program
from fpga.demand_compile import prepare_visual_text, pack_edge, unpack_edge
from fpga.font_v2 import load_font


@dataclass(frozen=True)
class Endpoint:
    x: int
    layer: int
    delta: int
    key: str
    shape: int
    op: str = 'PAINT'
    top: int = 0
    bottom: int = 0

    @property
    def packed(self):
        return pack_edge(self.x, self.layer, self.delta == 1, self.op == 'TEXT',
                         self.shape if self.op == 'TEXT' else 0, self.top, self.bottom)

    @property
    def order(self):
        # RD03 orders coincident endpoints STOP before START, then by packed word.
        # Geometry identity breaks otherwise identical solid records.
        return self.x, self.delta, self.packed, self.key


def solid_specs(scene):
    """Normalize geometry but retain unclipped origins for correct corner traversal."""
    width, height = canvas_size(scene)
    for ident, raw in enumerate(scene.get('shapes', [])):
        rect = normalize_rect(dict(raw, id=ident))
        if (rect['w'] > 0 and rect['h'] > 0 and rect['x'] < width
                and rect['x']+rect['w'] > 0 and rect['y'] < height
                and rect['y']+rect['h'] > 0):
            yield rect


def visual_text(scene, font=None):
    width, height = canvas_size(scene)
    # Text source priority is layer, then original text order. Solid records
    # do not participate in source numbering or text snapshot deduplication.
    program = Program(dict(scene, width=width, height=height, shapes=[]))
    from fpga.font_v2 import load_scene_font
    return prepare_visual_text(program, load_scene_font(scene) if font is None else font)


def reference_endpoints(rects, text_edges, row, width, height):
    """Full independent row evaluation: direct circle spans + RD03 lifetime filter.

    No previous-bank state, profile cache or successor sorter is involved.
    Text edges are read directly from the production compiler's packed output.
    """
    result = []
    for rect in rects:
        span = _span_for_rect(rect, row)
        if span is None:
            continue
        left, right = (max(0, min(width, x)) for x in span)
        if left >= right:
            continue
        ident = rect['id']
        top, bottom = max(0, rect['y']), min(height, rect['y']+rect['h'])
        for x, delta, name in ((left, 1, 'start'), (right, -1, 'stop')):
            result.append(Endpoint(x, rect['layer'], delta, f'rect:{ident}:{name}',
                                   ident, 'PAINT', top, bottom))
    for word in text_edges:
        e = unpack_edge(word)
        if e['top'] <= row < e['bottom']:
            source = e['source']
            name = 'start' if e['start'] else 'stop'
            result.append(Endpoint(e['x'], e['layer'], 1 if e['start'] else -1,
                                   f'text:{source}:{name}', source, 'TEXT', e['top'], e['bottom']))
    return tuple(sorted(result, key=lambda e: e.order))
