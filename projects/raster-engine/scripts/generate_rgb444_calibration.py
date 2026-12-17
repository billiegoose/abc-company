#!/usr/bin/env python3
"""Generate versioned, editable RGB444 capture stimuli and digital references."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import zlib

ROOT = Path(__file__).resolve().parents[1]
WIDTH, HEIGHT = 1920, 1080
BACKGROUND = '#777777'
PREFIX = 'calibration-rgb444-v1-'


def rgb8(color):
    return [int(color[i:i+2], 16) for i in (1, 3, 5)]


def expanded(code):
    return '#' + ''.join(f'{17*n:02x}' for n in code)


def samples():
    for channel, name in enumerate(('red', 'green', 'blue', 'neutral')):
        colors = []
        for level in range(16):
            code = [level if channel in (i, 3) else 0 for i in range(3)]
            colors.append((f'{name}-{level:02d}', expanded(code)))
        yield name, 'fit', colors
    yield 'mixed', 'fit', [
        ('yellow', '#ffff00'), ('cyan', '#00ffff'), ('magenta', '#ff00ff'),
        ('amber-background', '#060200'), ('amber-background-alt', '#050100'),
        ('amber-dim', '#5b2400'), ('amber-highlight', '#dd5800'),
        ('amber-bright', '#ff3400'), ('editor-blue', '#92d0e1'),
        ('editor-background', '#101827'),
        *[(f'mixed-{r:x}{g:x}{b:x}', expanded((r, g, b))) for r, g, b in (
            (4,4,0), (4,0,4), (0,4,4), (12,12,0), (12,0,12), (0,12,12),
            (4,8,12), (12,4,8), (8,12,4), (15,8,4), (4,15,8), (8,4,15),
            (1,1,0), (2,1,0), (3,1,0), (4,2,0), (6,3,0), (8,4,0),
            (10,5,0), (12,6,0), (14,7,0), (15,15,8))],
    ]
    yield 'validation', 'validation', [
        (f'heldout-{r:x}{g:x}{b:x}', expanded((r,g,b))) for r,g,b in (
            (1,2,0), (2,0,1), (0,1,2), (3,2,0), (6,2,0), (9,3,0),
            (13,4,0), (15,6,0), (2,5,9), (9,2,5), (5,9,2), (14,7,3),
            (3,14,7), (7,3,14), (15,15,3), (3,15,15), (15,3,15),
            (1,2,3), (3,5,7), (7,9,11), (11,13,15), (2,2,1),
            (8,8,7), (14,14,13), (0,7,15), (15,0,7), (7,15,0),
            (5,5,10), (10,5,5), (5,10,5), (14,1,8), (8,14,1))]


def make_page(index, name, role, colors):
    page_id = PREFIX + name
    scene = dict(width=WIDTH, height=HEIGHT, font='Anana-Regular-v2.bin',
                 layers=[dict(id='background', name='Neutral surround', color=BACKGROUND)],
                 shapes=[], texts=[], textBuffers={}, paletteEvents=[], objectFolders=[])
    layers = {}
    def rectangle(label, color, rect):
        if color not in layers:
            layer = f'layer-{len(layers)+1}'
            layers[color] = layer
            scene['layers'].append(dict(id=layer, name=label, color=color))
        shape_id = len(scene['shapes'])+1
        scene['shapes'].append(dict(id=shape_id, **dict(zip(('x','y','w','h'), rect)),
                                    radius=0, layerId=layers[color]))
        return shape_id
    marks = []
    # Four unequal white corner rectangles; their extents identify orientation.
    for label, rect in [('top-left', [48,48,96,48]), ('top-right', [1824,48,48,96]),
                        ('bottom-left', [48,960,48,72]), ('bottom-right', [1800,984,72,48])]:
        marks.append(dict(id=label, rect=rect, color='#ffffff',
                          shape_id=rectangle(label, '#ffffff', rect)))
    # Three fixed-position black/white bits distinguish the six page IDs.
    for bit in range(3):
        rect = [852+80*bit, 48, 56, 48]
        color = '#ffffff' if index & (1 << bit) else '#000000'
        marks.append(dict(id=f'page-bit-{bit}', rect=rect, color=color,
                          shape_id=rectangle('Registration', color, rect)))
    patches = []
    # Four columns, up to eight rows; only four patches intersect any scanline.
    # For 16-patch ramps use a larger 4x4 layout.
    rows = (len(colors)+3)//4
    pitch_y = 800//rows
    h = pitch_y-24
    for i, (label,color) in enumerate(colors):
        rect = [120+420*(i%4), 140+pitch_y*(i//4), 360, h]
        x,y,w,h = rect
        values = rgb8(color)
        code = [v>>4 for v in values]
        patches.append(dict(id=label, role=role, rect=rect,
                            sample_rect=[x+40,y+16,w-80,h-32], intended_rgb8=values,
                            rgb444=code, rgb444_hex=''.join(f'{n:x}' for n in code),
                            reference_rgb8=[17*n for n in code],
                            shape_id=rectangle(label,color,rect)))
    return scene, dict(id=page_id, index=index, role=role, scene=f'scenes/{page_id}.json',
                       reference=f'{page_id}.png', registration=marks, patches=patches)


def png(scene):
    """Unmanaged 8-bit RGB PNG of the digital nibble-replicated stimulus."""
    palette = {layer['id']: bytes(17*(v>>4) for v in rgb8(layer['color']))
               for layer in scene['layers']}
    raw = bytearray(palette['background'] * WIDTH * HEIGHT)
    for shape in scene['shapes']:
        x,y,w,h = (shape[k] for k in ('x','y','w','h'))
        line = palette[shape['layerId']]*w
        for row in range(y,y+h):
            start = 3*(row*WIDTH+x)
            raw[start:start+len(line)] = line
    def chunk(kind, data):
        return (struct.pack('>I',len(data))+kind+data+
                struct.pack('>I',zlib.crc32(kind+data)))
    stride = WIDTH*3
    scan = b''.join(b'\0'+raw[i:i+stride] for i in range(0,len(raw),stride))
    # Fixed DEFLATE strategy for stable output without a third-party image library.
    encoder = zlib.compressobj(9, zlib.DEFLATED, 15, 8, zlib.Z_FIXED)
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',WIDTH,HEIGHT,8,2,0,0,0))+
            chunk(b'IDAT',encoder.compress(scan)+encoder.flush())+chunk(b'IEND',b''))


def json_bytes(value):
    return (json.dumps(value, indent=2)+'\n').encode()


def artifacts():
    base = Path('testdata/rgb444-calibration')
    manifest = dict(version=1, width=WIDTH, height=HEIGHT, refresh_hz=60,
                    coordinate_convention='x,y,width,height; top-left origin; half-open bounds',
                    quantization='RGB8 high nibble; reference RGB8 = RGB444 nibble * 17',
                    background_rgb444=[7,7,7], pages=[])
    for index,(name,role,colors) in enumerate(samples(),1):
        scene,page = make_page(index,name,role,colors)
        scene_data, reference = json_bytes(scene), png(scene)
        page.update(scene_sha256=sha256(scene_data).hexdigest(),
                    reference_sha256=sha256(reference).hexdigest())
        manifest['pages'].append(page)
        yield Path(page['scene']), scene_data
        yield base/page['reference'], reference
    yield base/'manifest.json', json_bytes(manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Verify checked-in bytes without writing')
    args = parser.parse_args()
    for path,data in artifacts():
        destination = ROOT/path
        if args.check:
            if not destination.exists() or destination.read_bytes() != data:
                raise SystemExit(f'Stale calibration artifact: {path}')
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
        print(path)


if __name__ == '__main__':
    main()
