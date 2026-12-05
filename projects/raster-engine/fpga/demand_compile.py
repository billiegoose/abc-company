"""Compile RD03 solids and wrapped visual lines into Y lifetimes and Unicode ranges."""
from dataclasses import dataclass
import struct

from fpga.demand import GLYPH_HEIGHT, Program, snapshot, visual_lines
from fpga.font_v2 import load_scene_font
from fpga.demand_layout import font_layout_signature
from fpga.image import rgb444

MAGIC = 0x33304452  # RD03 visual-line descriptors
WIDTH, HEIGHT = 1920, 1080
MAX_NODES, MAX_TEXTS, MAX_CODEPOINTS = 255, 64, 4095
PALETTE_OFFSET = 0x100
EDGES_OFFSET = 0x200
TEXTS_OFFSET = 0x1200
CODEPOINTS_OFFSET = 0x1500
FILENAME = 'demand-scene.bin'


def signed(value, bits):
    if not -(1 << (bits-1)) <= value < 1 << (bits-1):
        raise ValueError('TEXT coordinate exceeds signed field')
    return value & ((1 << bits)-1)


def unpack_signed(value, bits):
    return value-(1 << bits) if value & (1 << (bits-1)) else value


def pack_text(first, end, left, width, top, layer):
    return (first | (end << 12) | (signed(left, 13) << 24) | (width << 37)
            | (signed(top, 13) << 48) | (layer << 61))


def unpack_text(word):
    return dict(first=word & 4095, end=(word >> 12) & 4095,
                left=unpack_signed((word >> 24) & 8191, 13),
                width=(word >> 37) & 2047,
                top=unpack_signed((word >> 48) & 8191, 13), layer=(word >> 61) & 63)


def pack_edge(x, layer, start, text, source, top, bottom):
    return (x | (layer << 11) | (int(start) << 17) | (int(text) << 18)
            | (source << 19) | (top << 25) | (bottom << 36))


def unpack_edge(word):
    return dict(x=word & 2047, layer=(word >> 11) & 63,
                start=bool((word >> 17) & 1), text=bool((word >> 18) & 1),
                source=(word >> 19) & 63, top=(word >> 25) & 2047,
                bottom=(word >> 36) & 2047)


@dataclass(frozen=True)
class DemandImage:
    palette: tuple
    edges: tuple
    texts: tuple
    codepoints: tuple
    font_layout: int = 0

    def to_bytes(self):
        data = bytearray(CODEPOINTS_OFFSET+4*len(self.codepoints))
        struct.pack_into('<64H', data, PALETTE_OFFSET, *self.palette)
        for i, word in enumerate(self.edges):
            struct.pack_into('<Q', data, EDGES_OFFSET+8*i, word)
        for i, word in enumerate(self.texts):
            data[TEXTS_OFFSET+9*i:TEXTS_OFFSET+9*i+9] = word.to_bytes(9, 'little')
        for i, cp in enumerate(self.codepoints):
            struct.pack_into('<I', data, CODEPOINTS_OFFSET+4*i, cp)
        struct.pack_into('<I', data, 32, self.font_layout)
        struct.pack_into('<8I', data, 0, MAGIC, WIDTH | (HEIGHT << 16),
                         len(self.edges)//2, len(self.edges), len(self.texts),
                         len(self.codepoints), (self.font_layout+sum(data[PALETTE_OFFSET:])) & 0xffffffff, len(data))
        return bytes(data)


def prepare_visual_text(program, font):
    """Shared RD03 text preparation, with clipping to the program viewport.

    Return descriptor words, deduplicated Unicode storage and packed endpoints.
    Only the scene exporter requires a fixed 1920x1080 viewport; the geometry
    experiment can use these identical layout rules at native scene dimensions.
    """
    canvas_width, height = program.width, program.height
    nodes = [n for events in program.events.values() for op, n in events
             if op == 'ENTER' and n.left < canvas_width and n.left+n.width > 0
             and n.top < height]
    text_nodes = sorted((n for n in nodes if n.text), key=lambda n: (n.layer, n.order))
    codepoints, texts, snapshots, edges = [], [], {}, []
    for n in text_nodes:
        if n.width > WIDTH:
            raise ValueError('TEXT width exceeds RD03 range')
        points = snapshot(program.buffers, n.pointer, n.length)
        for row, (first, end, width) in enumerate(visual_lines(points, n.width, font)):
            top = n.top+row*font.line_height
            bottom = min(height, top+font.line_height, n.top+n.height)
            if top >= bottom:
                break
            if not width or bottom <= 0 or n.left+width <= 0:
                continue
            if points not in snapshots:
                snapshots[points] = len(codepoints)
                codepoints.extend(points)
                if len(codepoints) > MAX_CODEPOINTS:
                    raise ValueError('RD03 exceeds 4095 Unicode codepoints')
            base = snapshots[points]
            source = len(texts)
            if source >= MAX_TEXTS:
                raise ValueError('RD03 exceeds 64 visual TEXT lines')
            texts.append(pack_text(base+first, base+end, n.left, width, top, n.layer))
            edges.append(pack_edge(max(0, n.left), n.layer, True, True, source, max(0, top), bottom))
            edges.append(pack_edge(min(canvas_width, n.left+width), n.layer, False, True, source, max(0, top), bottom))
    return tuple(texts), tuple(codepoints), tuple(edges)


def compile_scene(scene, font=None):
    if (scene['width'], scene['height']) != (WIDTH, HEIGHT):
        raise ValueError('RD03 target requires 1920 x 1080')
    font = load_scene_font(scene) if font is None else font
    program = Program(scene)
    nodes = [n for events in program.events.values() for op, n in events
             if op == 'ENTER' and n.left < WIDTH and n.left+n.width > 0
             and n.top < HEIGHT]
    texts, codepoints, text_edges = prepare_visual_text(program, font)
    edges = list(text_edges)
    for n in nodes:
        if not n.text:
            top, bottom = max(0, n.top), min(HEIGHT, n.top+n.height)
            edges.append(pack_edge(max(0, n.left), n.layer, True, False, 0, top, bottom))
            edges.append(pack_edge(min(WIDTH, n.left+n.width), n.layer, False, False, 0, top, bottom))
    if len(edges)//2 > MAX_NODES:
        raise ValueError('RD03 exceeds 255 visible rectangle and line records')
    edges.sort(key=lambda w: (w & 2047, (w >> 17) & 1, w))
    palette = tuple(rgb444(c) for c in scene['palette'])
    if len(palette) != 64:
        raise ValueError('RD03 requires 64 palette entries')
    image = DemandImage(palette, tuple(edges), tuple(texts), tuple(codepoints),
                        font_layout_signature(font) if texts else 0)
    decode_scene(image.to_bytes())
    return image


def decode_scene(data):
    if len(data) < CODEPOINTS_OFFSET:
        raise ValueError('truncated RD03 scene')
    magic, dimensions, nodes, edges, texts, cps, checksum, length = struct.unpack_from('<8I', data)
    layout, = struct.unpack_from('<I', data, 32)
    if (magic != MAGIC or dimensions != WIDTH | (HEIGHT << 16) or
            not 0 <= nodes <= MAX_NODES or edges != nodes*2 or
            texts > min(nodes, MAX_TEXTS) or cps > MAX_CODEPOINTS or
            length != len(data) or length != CODEPOINTS_OFFSET+4*cps or
            checksum != (layout+sum(data[PALETTE_OFFSET:])) & 0xffffffff):
        raise ValueError('invalid RD03 header or checksum')
    palette = struct.unpack_from('<64H', data, PALETTE_OFFSET)
    edge_words = struct.unpack_from('<'+str(edges)+'Q', data, EDGES_OFFSET)
    text_words = tuple(int.from_bytes(data[TEXTS_OFFSET+9*i:TEXTS_OFFSET+9*i+9], 'little') for i in range(texts))
    points = struct.unpack_from('<'+str(cps)+'I', data, CODEPOINTS_OFFSET)
    if any(c > 4095 for c in palette) or any(cp > 0x10ffff or 0xd800 <= cp <= 0xdfff for cp in points):
        raise ValueError('invalid palette or Unicode scalar')
    previous = 0
    for word in edge_words:
        e = unpack_edge(word)
        if (word >> 47 or not previous <= e['x'] <= WIDTH or not e['layer']
                or not 0 <= e['top'] < e['bottom'] <= HEIGHT or
                (e['text'] and e['source'] >= texts)):
            raise ValueError('invalid RD03 endpoint')
        previous = e['x']
    for word in text_words:
        t = unpack_text(word)
        if (word >> 67 or not t['first'] < t['end'] <= cps or
                not 1 <= t['width'] <= WIDTH or not t['layer']):
            raise ValueError('invalid RD03 TEXT descriptor')
    if any(data[36:PALETTE_OFFSET]) or any(data[PALETTE_OFFSET+128:EDGES_OFFSET]):
        raise ValueError('nonzero RD03 reserved bytes')
    if any(data[EDGES_OFFSET+8*edges:TEXTS_OFFSET]) or any(data[TEXTS_OFFSET+9*texts:CODEPOINTS_OFFSET]):
        raise ValueError('nonzero RD03 unused node storage')
    image = DemandImage(tuple(palette), tuple(edge_words), text_words, tuple(points), layout)
    reference_scene(image)  # Validate endpoint pairing and source ownership too.
    return image


def reference_scene(image):
    """Recover node semantics from an RD03 file for independent pixel checks."""
    shapes, texts, buffers = [], [], {}
    openings, bounds = {}, {}
    for word in image.edges:
        e = unpack_edge(word)
        if e['text']:
            bounds.setdefault(e['source'], []).append(e)
        else:
            key = (e['layer'], e['top'], e['bottom'])
            stack = openings.setdefault(key, [])
            if e['start']:
                stack.append(e['x'])
            else:
                if not stack:
                    raise ValueError('unbalanced RD03 solid endpoints')
                left = stack.pop()
                if left >= e['x']:
                    raise ValueError('empty RD03 solid interval')
                shapes.append(dict(x=left, y=e['top'], w=e['x']-left,
                                   h=e['bottom']-e['top'], layer=e['layer']))
    if any(openings.values()):
        raise ValueError('unterminated RD03 solid endpoints')
    previous_layer = 0
    for i, word in enumerate(image.texts):
        t = unpack_text(word)
        pair = bounds.get(i, [])
        if len(pair) != 2 or not pair[0]['start'] or pair[1]['start']:
            raise ValueError('unbalanced RD03 TEXT endpoints')
        left, right = pair
        if (left['layer'] != t['layer'] or right['layer'] != t['layer'] or
                t['layer'] < previous_layer or left['x'] != max(0, t['left']) or
                right['x'] != min(WIDTH, t['left']+t['width']) or
                left['top'] != max(0, t['top']) or left['top'] != right['top'] or
                left['bottom'] != right['bottom'] or left['bottom'] <= left['top'] or
                right['bottom']-t['top'] > GLYPH_HEIGHT):
            raise ValueError('inconsistent RD03 TEXT ownership')
        previous_layer = t['layer']
        buffers[str(i)] = ''.join(chr(cp) for cp in image.codepoints[t['first']:t['end']])
        texts.append(dict(x=t['left'], y=t['top'], w=t['width'],
                          h=left['bottom']-t['top'], layer=t['layer'], buffer_ptr=str(i)))
    colors = ['#'+''.join(f'{((c >> shift) & 15)*17:02x}' for shift in (8, 4, 0)) for c in image.palette]
    return dict(width=WIDTH, height=HEIGHT, palette=colors,
                shapes=shapes, texts=texts, textBuffers=buffers)
