"""Lower RECT/TEXT scenes to Y events referencing an independent RFV2 font.

Text layout (UTF-8, wrapping and kerning) is a compiler operation. The FPGA
fetches glyph rows, clips masks, composites layers and builds X programs.
No visible scanlines or X programs are stored in this representation.
"""
from dataclasses import dataclass
import heapq
import struct
from fpga.format import WIDTH, HEIGHT
from fpga.image import rgb444
from fpga.font_v2 import load_font, load_scene_font

MAGIC = 0x34305952  # RY04
PALETTE_OFFSET = 0x100
ROWS_OFFSET = 0x200
EVENTS_OFFSET = 0x1000
EVENT_CAPACITY = 4096
LANES = 64


def font_row(font, address):
    """Decode the event's (glyph ID, local Y) reference using the RFV2 asset."""
    glyph = address >> 5
    width = (font.metadata[glyph] >> 26) & 31
    return font.rows[glyph][address & 31] & ((1 << width)-1)


def pack_event(lane, p):
    font_start = 0 if p.solid else (p.glyph << 5)+p.top-p.glyph_y
    return (p.left | (p.right << 11) | (p.top << 22) | (p.bottom << 33) |
            (p.layer << 44) | (int(p.solid) << 50) | (font_start << 51) |
            (p.shift << 64) | (lane << 69))


def square_scene(scene):
    return dict(scene, shapes=[dict(s, radius=0) for s in scene.get('shapes', [])], paletteEvents=[])


def placed_glyphs(spec, buffers, font):
    from compiler.binary_text import TextSource, decode_utf8, LINE_ADVANCE
    source = TextSource.create(spec, buffers)
    # Preserve the legacy RY04 default font leading; native alternates use
    # their own line cell. Production RD03/RDC2 has no extra leading.
    line_advance = LINE_ADVANCE if font.line_height == 32 else font.line_height
    index, forced, line = 0, -1, 0
    while index < len(source.data) and line*line_advance < spec['h']:
        history, following_forced = [], -1
        while index < len(source.data):
            byte_index = index
            code, index = decode_utf8(source.data, index)
            if code == 10:
                break
            if code is None:
                continue
            if code < 32:
                continue
            glyph = font.mapping.get(code, 0)
            meta = dict(width=(font.metadata[glyph] >> 26) & 31)
            origin = max([0]+[old_x+font.advance(old_glyph, glyph, font.spacing)
                              for old_glyph, old_x in history])
            if origin+meta['width'] > spec['w']:
                if meta['width'] > spec['w'] and byte_index == forced:
                    origin = 0
                else:
                    index = byte_index
                    if meta['width'] > spec['w']:
                        following_forced = byte_index
                    break
            yield glyph, spec['x']+origin, spec['y']+line*line_advance
            history = (history+[(glyph, origin)])[-2:]
        forced = following_forced
        line += 1


@dataclass(frozen=True)
class Primitive:
    top: int
    bottom: int
    left: int
    right: int
    layer: int
    solid: bool
    glyph: int = 0
    glyph_y: int = 0
    shift: int = 0


@dataclass(frozen=True)
class SceneProgram:
    palette: tuple
    primitives: tuple
    events: tuple
    rows: tuple
    font: object
    lanes: int
    metrics: dict

    def to_bytes(self):
        sections = [(PALETTE_OFFSET, struct.pack('<64H', *self.palette)),
                    (ROWS_OFFSET, struct.pack('<1081H', *self.rows)),
                    (EVENTS_OFFSET, b''.join(pack_event(lane, p).to_bytes(10, 'little') for lane, p in self.events))]
        data = bytearray(EVENTS_OFFSET+10*len(self.events))
        checksum = sum(sum(raw) for _, raw in sections) & 0xffffffff
        struct.pack_into('<8I', data, 0, MAGIC, WIDTH | (HEIGHT << 16),
                         len(self.events), 0, checksum, self.lanes, 0, 0)
        for offset, raw in sections:
            data[offset:offset+len(raw)] = raw
        return bytes(data)


def compile_scene(scene, font=None):
    from compiler.binary_text import normalize_text
    font = load_scene_font(scene) if font is None else font
    from compiler.engine import canvas_size, normalize_rect
    if canvas_size(scene) != (WIDTH, HEIGHT):
        raise ValueError('Dynamic engine requires 1920 × 1080')
    palette = tuple(rgb444(c) for c in scene['palette'])
    if len(palette) != 64:
        raise ValueError('Expected 64 palette entries')
    codes, primitives = set(), []
    for shape in scene.get('shapes', []):
        r = normalize_rect(shape)
        if not 0 <= r['y'] < HEIGHT:
            continue
        left, right = max(0, r['x']), min(WIDTH, r['x']+r['w'])
        bottom = min(HEIGHT, r['y']+r['h'])
        if left < right and r['y'] < bottom:
            primitives.append(Primitive(r['y'], bottom, left, right, r['layer'], True))
    for raw in scene.get('texts', []):
        spec = normalize_text(raw)
        if not 0 <= spec['y'] < HEIGHT or not spec['w'] or not spec['h']:
            continue
        for code, x, y in placed_glyphs(spec, scene.get('textBuffers', {}), font):
            top, bottom = max(0, y), min(HEIGHT, spec['y']+spec['h'], y+font.line_height)
            left, right = max(0, x), min(WIDTH, spec['x']+spec['w'], x+21)
            if top >= bottom or left >= right:
                continue
            codes.add(code)
            primitives.append(Primitive(top, bottom, left, right, spec['layer'], False,
                                        code, y, left-x))
    # Interval coloring assigns a physical lane only for the rows on which
    # a primitive is alive. Glyph overlap remains independent and transparent.
    active, free, lanes = [], [], 0
    buckets = [[] for _ in range(HEIGHT+1)]
    for p in sorted(primitives, key=lambda p: p.top):
        while active and active[0][0] <= p.top:
            _, lane = heapq.heappop(active)
            heapq.heappush(free, lane)
        if free:
            lane = heapq.heappop(free)
        else:
            lane, lanes = lanes, lanes+1
        heapq.heappush(active, (p.bottom, lane))
        buckets[p.top].append((lane, p))
        # Expiry is checked from bottom in hardware; no CLEAR instructions.
    events, rows = [], []
    for bucket in buckets:
        rows.append(len(events))
        events.extend(bucket)
    row_active = [sum(p.top <= y < p.bottom for p in primitives) for y in range(HEIGHT)]
    metrics = dict(primitives=len(primitives), glyphs=len(codes), lanes=lanes,
                   font_words=1024, font_bytes=len(font.binary),
                   peak_events=max(map(len, buckets)), peak_active=max(row_active, default=0))
    if lanes > LANES or len(events) > EVENT_CAPACITY:
        raise ValueError('Dynamic scene exceeds 64 active primitives, 4,096 events')
    metrics['worst_setup_records'] = max((len(b)+LANES for b in buckets), default=LANES)
    return SceneProgram(palette, tuple(primitives), tuple(events), tuple(rows), font, max(1, lanes), metrics)


def decode_scene(data, font=None):
    font = load_font() if font is None else font
    if len(data) < EVENTS_OFFSET:
        raise ValueError('Truncated Y program')
    magic, dimensions, event_count, font_count, checksum, lanes, font_index_base, reserved1 = struct.unpack_from('<8I', data)
    if (magic != MAGIC or dimensions != WIDTH | (HEIGHT << 16) or reserved1 or
            not 0 <= event_count <= EVENT_CAPACITY or font_count != 0 or font_index_base != 0 or
            not 1 <= lanes <= LANES or len(data) != EVENTS_OFFSET+10*event_count):
        raise ValueError('Invalid Y-program header')
    palette = struct.unpack_from('<64H', data, PALETTE_OFFSET)
    rows = struct.unpack_from('<1081H', data, ROWS_OFFSET)
    events = tuple(int.from_bytes(data[EVENTS_OFFSET+10*i:EVENTS_OFFSET+10*i+10], 'little') for i in range(event_count))
    sections = ((PALETTE_OFFSET, 128), (ROWS_OFFSET, 2162), (EVENTS_OFFSET, 10*event_count))
    if sum(sum(data[o:o+n]) for o, n in sections) & 0xffffffff != checksum:
        raise ValueError('Y-program checksum mismatch')
    if (any(c > 4095 for c in palette) or rows[0] != 0 or rows[-1] != event_count or
            any(a > b or b > event_count for a, b in zip(rows, rows[1:]))):
        raise ValueError('Invalid Y-program resources')
    for y in range(HEIGHT):
        seen = set()
        for word in events[rows[y]:rows[y+1]]:
            left, right = word & 2047, (word >> 11) & 2047
            top, bottom = (word >> 22) & 2047, (word >> 33) & 2047
            layer, solid = (word >> 44) & 63, (word >> 50) & 1
            base, shift, lane = (word >> 51) & 8191, (word >> 64) & 31, (word >> 69) & 63
            if (word >> 75 or not 0 <= left < right <= WIDTH or top != y or not top < bottom <= HEIGHT or
                    not layer or shift > 20 or lane >= lanes or lane in seen or
                    (not solid and (base >> 5 >= len(font.metadata) or (base & 31)+bottom-top > 32))):
                raise ValueError('Invalid RECT/TEXT event')
            seen.add(lane)
    return palette, rows, events, font
