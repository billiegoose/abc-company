"""Fixed 128-bit RECT/TEXT intermediate representation; no container ABI."""
from dataclasses import dataclass
from compiler.engine import canvas_size, normalize_rect
from compiler.binary_text import normalize_text, TextSource
from fpga.font_v2 import scene_font_name
from fpga.image import rgb444

RECT, TEXT = 0, 1

@dataclass(frozen=True)
class SceneIR:
    width: int
    height: int
    program: bytes
    palette: tuple
    text: bytes
    fonts: tuple


def pack(fields):
    word = shift = 0
    for value, bits in fields:
        if type(value) is not int or not 0 <= value < 1 << bits:
            raise ValueError(f'Value {value!r} does not fit u{bits}')
        word |= value << shift
        shift += bits
    assert shift == 128
    return word.to_bytes(16, 'little')


def signed(value):
    if not -32768 <= value <= 32767:
        raise ValueError('Coordinate outside i16')
    return value & 65535


def encode(scene):
    width, height = canvas_size(scene)
    if scene.get('paletteEvents'):
        raise ValueError('Neo frames require a constant palette')
    layers = scene.get('layers')
    layer_ids = {v['id']: i for i, v in enumerate(layers or [])}
    palette = tuple(rgb444(v['color']) for v in layers) if layers else tuple(map(rgb444, scene['palette']))
    if not 1 <= len(palette) <= 64:
        raise ValueError('Expected 1..64 palette entries')
    program, text, fonts, strings = bytearray(), bytearray(), [], {}
    def layer(raw):
        c = layer_ids[raw['layerId']] if 'layerId' in raw else raw['layer']
        if type(c) is not int or not 1 <= c < len(palette):
            raise ValueError('Invalid primitive layer')
        return c
    def geometry(op, r):
        return [(op,2),(r['layer'],6),(signed(r['x']),16),(signed(r['y']),16),(r['w'],16),(r['h'],16)]
    for raw in scene.get('shapes', []):
        r = normalize_rect(dict(raw, layer=layer(raw)))
        program.extend(pack(geometry(RECT,r)+[(v,12) for v in r['radii']]+[(0,8)]))
    for raw in scene.get('texts', []):
        r = normalize_text(dict(raw, layer=layer(raw)))
        data = TextSource.create(r, scene.get('textBuffers', {})).data
        name = scene_font_name(dict(scene, font=raw.get('font', scene_font_name(scene))))
        if name not in fonts:
            fonts.append(name)
        if data not in strings:
            strings[data] = len(text)
            text.extend(data)
        program.extend(pack(geometry(TEXT,r)+[(fonts.index(name),8),(strings[data],24),(len(data),24)]))
    return SceneIR(width,height,bytes(program),palette,bytes(text),tuple(fonts))


def instructions(ir):
    if len(ir.program)%16:
        raise ValueError('Truncated instruction')
    for i in range(0,len(ir.program),16):
        word = int.from_bytes(ir.program[i:i+16], 'little')
        def take(n):
            nonlocal word
            v = word & ((1<<n)-1)
            word >>= n
            return v
        op,c,x,y,w,h = (take(n) for n in (2,6,16,16,16,16))
        if not 1 <= c < len(ir.palette):
            raise ValueError('Invalid layer')
        r = dict(x=x-65536 if x&32768 else x,y=y-65536 if y&32768 else y,w=w,h=h,layer=c)
        if op == RECT:
            radii = tuple(take(12) for _ in range(4))
            tl,tr,br,bl = radii
            if take(8) or tl+tr>w or bl+br>w or tl+bl>h or tr+br>h:
                raise ValueError('Invalid RECT radii or reserved bits')
            yield op,dict(r,radii=radii)
        elif op == TEXT:
            font,offset,length = take(8),take(24),take(24)
            if font >= len(ir.fonts) or offset+length > len(ir.text):
                raise ValueError('Invalid TEXT resource reference')
            yield op,dict(r,font=ir.fonts[font],data=ir.text[offset:offset+length])
        else:
            raise ValueError('Reserved opcode')
