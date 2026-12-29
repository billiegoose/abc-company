"""Executable mixed X programs: one winning text source, evaluated on demand.

This is the reference contract for the replacement hardware, not RY04 decoding.
Y retains text nodes and advances their row; X instructions retain raw pointers.
No glyph placement or pixel rows are stored in the compiled scene.
"""
from dataclasses import dataclass, replace

from fpga.font_v2 import load_font

GLYPH_HEIGHT = 32


@dataclass(frozen=True)
class Node:
    key: int
    order: int
    text: bool
    left: int
    top: int
    width: int
    height: int
    layer: int
    pointer: str = ''
    length: int | None = None
    row: int = 0


@dataclass(frozen=True)
class Instruction:
    op: str
    left: int
    right: int
    layer: int
    background: int = 0
    node: Node | None = None


def snapshot(buffers, pointer, length=None):
    raw = buffers.get(str(pointer), buffers.get(pointer, b''))
    raw = raw.encode('utf-8') if isinstance(raw, str) else bytes(raw)
    if length is not None:
        raw = raw[:length]
    return tuple(ord(c) for c in raw.decode('utf-8', errors='ignore'))


class Program:
    """Persistent X nodes edited by ENTER/END Y events, including END_TEXT."""
    def __init__(self, scene):
        self.width = scene['width']
        self.height = scene['height']
        self.buffers = dict(scene.get('textBuffers', {}))
        self.events = {}
        self.active = {}
        self.y = -1
        order = 0
        for is_text, kind in ((False, 'shapes'), (True, 'texts')):
            for raw in scene.get(kind, []):
                if not 1 <= raw['layer'] <= 63:
                    raise ValueError('palette layer must be 1..63')
                n = Node(order, order, is_text, raw['x'], raw['y'], raw['w'],
                         raw['h'], raw['layer'], str(raw.get('buffer_ptr', '')),
                         raw.get('buffer_length'))
                order += 1
                if n.width <= 0 or n.height <= 0 or n.top+n.height <= 0:
                    continue
                self.events.setdefault(max(0, n.top), []).append(('ENTER', n))
                self.events.setdefault(n.top+n.height, []).append(
                    ('END_TEXT' if is_text else 'END_SOLID', n))

    def advance(self, y):
        if y < self.y:
            raise ValueError('Y cannot rewind')
        edits = []
        for row in range(self.y+1, y+1):
            for key, n in tuple(self.active.items()):
                if n.text:
                    self.active[key] = replace(n, row=n.row+1)
            for op, n in self.events.get(row, ()):
                edits.append((op, n.key))
                if op == 'ENTER':
                    self.active[n.key] = replace(n, row=max(0, row-n.top))
                else:
                    self.active.pop(n.key, None)
        self.y = y
        return edits

    def instructions(self):
        """Resolve bounding spans, never glyph ink, into executable X ops."""
        nodes = list(self.active.values())
        boundaries = sorted({0, self.width} | {
            max(0, min(self.width, x)) for n in nodes
            for x in (n.left, n.left+n.width)})
        result = []
        for left, right in zip(boundaries, boundaries[1:]):
            covering = [n for n in nodes if n.left <= left < n.left+n.width]
            background = max((n.layer for n in covering if not n.text), default=0)
            text = max((n for n in covering if n.text),
                       key=lambda n: (n.layer, n.order), default=None)
            if text is not None and text.layer > background:
                op = Instruction('TEXT', left, right, text.layer, background, text)
            else:
                op = Instruction('SOLID', left, right, background)
            if result and replace(result[-1], left=left, right=right) == op:
                result[-1] = replace(result[-1], right=right)
            else:
                result.append(op)
        return result


def line_glyphs(codepoints, width, font):
    """One unwrapped line; ignore controls and clip, preserving kerning overlap."""
    history, glyphs = [], []
    for cp in codepoints:
        if cp < 32:
            continue
        gid, x, glyph_width = place_glyph(cp, history, font)
        if x >= width:
            break
        glyphs.append((gid, x, glyph_width))
        history = (history+[(gid, x)])[-2:]
    return glyphs


def place_glyph(cp, history, font):
    gid = font.mapping.get(cp, 0)
    width = (font.metadata[gid] >> 26) & 31
    x = max((old_x+font.advance(old_gid, gid, font.spacing)
             for old_gid, old_x in history), default=0)
    return gid, x, width


def visual_lines(codepoints, width, font):
    """Yield exclusive Unicode ranges and whole-glyph extents, in line order."""
    first, right, history = 0, 0, []
    for index, cp in enumerate(codepoints):
        if cp == 10:
            yield first, index, right
            first, right, history = index+1, 0, []
        elif cp >= 32:
            gid, x, glyph_width = place_glyph(cp, history, font)
            if x+glyph_width > width:
                if history:
                    yield first, index, right
                    first, right, history = index, 0, []
                if glyph_width > width:
                    # Consume a glyph wider than the box on its own blank line.
                    yield first, index, 0
                    first = index+1
                    continue
                x = 0
            if x < 0:
                raise ValueError('RFV2 placement moves before the visual line origin')
            right = max(right, x+glyph_width)
            history = (history+[(gid, x)])[-2:]
    # Preserve the final visual line even when it contains no glyphs.
    yield first, len(codepoints), right



class TextRenderer:
    """One logical RFV2 rendering service; no per-object pixel masks."""
    def __init__(self, buffers, font=None):
        self.buffers = buffers
        self.font = load_font() if font is None else font
        self.glyph_reads = []
        self.evaluations = []
        self.layouts = {}
        self.rows = {}

    def pixel(self, node, x):
        self.evaluations.append((node.key, node.row, x))
        row_y = node.row
        if row_y >= GLYPH_HEIGHT:
            return False
        key = node.key
        if key not in self.layouts:
            data = snapshot(self.buffers, node.pointer, node.length)
            self.layouts[key] = line_glyphs(data, node.width, self.font)
        ink = False
        for gid, origin, width in self.layouts[key]:
            offset = x-node.left-origin
            if 0 <= offset < width:
                row_key = (gid, row_y)
                if row_key not in self.rows:
                    self.glyph_reads.append((node.key, gid, row_y))
                    self.rows[row_key] = self.font.rows[gid][row_y]
                ink |= bool((self.rows[row_key] >> offset) & 1)
        return ink


def execute(instructions, renderer):
    """Execute SOLID/TEXT instructions into layer indices, with no lower text."""
    row = bytearray()
    for ins in instructions:
        if ins.left != len(row) or ins.right <= ins.left:
            raise ValueError('X instructions must cover the row without gaps')
        if ins.op == 'SOLID':
            row.extend(bytes([ins.layer])*(ins.right-ins.left))
        elif ins.op == 'TEXT' and ins.node is not None:
            row.extend(ins.layer if renderer.pixel(ins.node, x) else ins.background
                       for x in range(ins.left, ins.right))
        else:
            raise ValueError('unknown X instruction')
    return row
