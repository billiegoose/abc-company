"""Independent indexed-pixel oracle for translator regression tests."""
import json
import sys
from translate_scene import canvas_size, normalize_rect, normalize_text, load_scene_font, _span_for_rect
from compiler.binary_text import RFV2TextSource

scene = json.load(open(sys.argv[1]))
w, h = canvas_size(scene)
layer_ids = {layer['id']: i for i, layer in enumerate(scene.get('layers', []))}
def numeric(raw):
    return dict(raw, layer=layer_ids[raw['layerId']] if 'layerId' in raw else raw['layer'])
rects = [normalize_rect(numeric(r)) for r in scene.get('shapes', [])]
font = load_scene_font(scene)
texts = [RFV2TextSource(normalize_text(numeric(t)), scene.get('textBuffers', {}), font) for t in scene.get('texts', []) if t.get('w', t.get('width', 0)) and t.get('h', t.get('height', 0))]
for y in range(h):
    row = bytearray(w)
    for r in sorted(rects, key=lambda r: r['layer']):
        span = _span_for_rect(r, y)
        if span:
            a,b = max(0,span[0]),min(w,span[1])
            if a < b:
                row[a:b] = bytes([r['layer']])*(b-a)
    for t in texts:
        bits = t.scanline_bits(y,w)
        while bits:
            bit = bits & -bits
            x = bit.bit_length()-1
            row[x] = max(row[x],t.spec['layer'])
            bits ^= bit
    sys.stdout.buffer.write(row)
