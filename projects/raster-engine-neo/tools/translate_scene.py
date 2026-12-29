"""Lower scene-editor JSON to Neo frame resources (JSON transport)."""
import argparse
from functools import lru_cache
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'raster-engine'))
from compiler.engine import canvas_size, normalize_rect, circle_insets, _span_for_rect
from compiler.binary_text import normalize_text, TextSource
from fpga.font_v2 import load_scene_font, scene_font_name, DEFAULT_FONT
from fpga.demand import visual_lines, line_glyphs
from fpga.image import rgb444


@lru_cache(maxsize=2048)
def profile(radius):
    return tuple(circle_insets(radius))


@lru_cache(maxsize=16)
def cached_font(name, revision):
    return load_scene_font({'font': name})


@lru_cache(maxsize=1024)
def text_layout(font, data, width):
    points = tuple(map(ord, data.decode('utf-8', errors='ignore')))
    return tuple(tuple(line_glyphs(points[first:end], extent, font))
                 for first, end, extent in visual_lines(points, width, font))


@lru_cache(maxsize=8192)
def cropped_glyph(font, gid, left, right, top, bottom):
    mask = (1 << (right-left))-1
    rows = tuple((bits >> left) & mask for bits in font.rows[gid][top:bottom])
    first = next((i for i, bits in enumerate(rows) if bits), len(rows))
    if first == len(rows):
        return None
    last = len(rows)
    while not rows[last-1]:
        last -= 1
    rows = rows[first:last]
    union = 0
    for bits in rows:
        union |= bits
    shift = (union & -union).bit_length()-1
    return shift, first, union.bit_length()-shift, tuple(bits >> shift for bits in rows)


@lru_cache(maxsize=2048)
def rect_pieces(w, h, radii_tuple, clip_left, clip_top, clip_right, clip_bottom):
    x = y = c = 0
    r = dict(x=0, y=0, w=w, h=h, radii=radii_tuple)
    result = []
    def shape(x, y, w, h, c, offsets=(), corners=0):
        if w > 0 and h > 0:
            result.append((x, y, w, h, offsets, corners))
    radii = set(r['radii']) - {0}
    if not radii:
        left, top = max(clip_left, x), max(clip_top, y)
        shape(left, top, min(clip_right, x+w)-left, min(clip_bottom, y+h)-top, c)
    elif len(radii) == 1 and clip_left == 0 and clip_top == 0 and clip_right == w and clip_bottom == h:
        tl, tr, br, bl = r['radii']
        corners = (8 if tl else 0) | (4 if tr else 0) | (2 if bl else 0) | (1 if br else 0)
        shape(x, y, w, h, c, profile(next(iter(radii))), corners)
        return tuple(result)
    elif clip_left == 0 and clip_top == 0 and clip_right == w and clip_bottom == h:
        tl, tr, br, bl = r['radii']
        cut_x, cut_y = max(tl, bl), max(tl, tr)
        if cut_x + max(tr, br) <= w and cut_y + max(bl, br) <= h:
            # Disjoint quadrants contain their entire corner squares.
            for dx, dy, sw, sh, radius, corner in (
                (0, 0, cut_x, cut_y, tl, 8),
                (cut_x, 0, w-cut_x, cut_y, tr, 4),
                (0, cut_y, cut_x, h-cut_y, bl, 2),
                (cut_x, cut_y, w-cut_x, h-cut_y, br, 1),
            ):
                shape(dx, dy, sw, sh, c, profile(radius), corner if radius else 0)
            return tuple(result)
        # Corner-anchored rectangles may overlap. Choose their extents
        # from the adjacent tangent points, or a shared interior cut.
        tl, tr, br, bl = r['radii']
        profiles = {radius: profile(radius) for radius in set(r['radii'])}
        # Each candidate is constrained by the actual rasterized spans,
        # not just the nominal corner squares.
        expected = [_span_for_rect(r,y+row) for row in range(h)]
        pieces = []
        for radius, corner in ((tl,8),(tr,4),(bl,2),(br,1)):
            left = corner in (8,2)
            top = corner in (8,4)
            best = None
            # Maximal safe width for each possible anchored height.
            limit = w
            for sh in range(1,h+1):
                k = sh-1
                row = k if top else h-1-k
                inset = profiles[radius][k] if k < radius else 0
                span = expected[row]
                if not span or (left and x+inset < span[0]) or (not left and x+w-inset > span[1]):
                    break
                limit = min(limit, span[1]-x if left else x+w-span[0])
                if sh >= max(1,radius) and limit >= max(1,radius):
                    # Prefer the largest safe corner-anchored rectangle.
                    if best is None or limit*sh > best[0]*best[1]:
                        best = (limit,sh)
            if best:
                sw,sh = best
                pieces.append((0 if left else w-sw,0 if top else h-sh,sw,sh,radius,corner))
        def span_at(piece,row):
            dx,dy,sw,sh,radius,corner = piece
            k = row-dy
            if not 0 <= k < sh:
                return None
            if corner in (2,1):
                k = sh-1-k
            inset = profiles[radius][k] if k < radius else 0
            return dx+(inset if corner in (8,2) else 0),dx+sw-(inset if corner in (4,1) else 0)
        for row,span in enumerate(expected):
            merged = []
            for left,right in sorted(v for p in pieces if (v := span_at(p,row)) and v[0]<v[1]):
                if merged and left <= merged[-1][1]:
                    merged[-1][1] = max(merged[-1][1],right)
                else:
                    merged.append([left,right])
            if merged != ([[span[0]-x,span[1]-x]] if span and span[0]<span[1] else []):
                break
        else:
            for dx,dy,sw,sh,radius,corner in pieces:
                shape(x+dx,y+dy,sw,sh,c,profiles[radius],corner if radius else 0)
            return tuple(result)
    if radii:
        # A single Neo shape has only one shared corner profile.
        # Coalesce identical clipped spans into rectangular bands.
        previous, start = None, max(clip_top, y)
        bottom = min(clip_bottom, y+h)
        for row in range(start, bottom+1):
            span = _span_for_rect(r, row) if row < bottom else None
            if span:
                span = (max(clip_left, span[0]), min(clip_right, span[1]))
                if span[0] >= span[1]:
                    span = None
            if span != previous:
                if previous:
                    shape(previous[0], start, previous[1]-previous[0], row-start, c)
                previous, start = span, row

    return tuple(result)


def translate(scene):
    width, height = canvas_size(scene)
    if scene.get('paletteEvents'):
        raise ValueError('Neo frames require a constant palette')
    layers = scene.get('layers')
    layer_ids = {layer['id']: i for i, layer in enumerate(layers or [])}
    palette = [rgb444(layer['color']) for layer in layers] if layers else [rgb444(c) for c in scene['palette']]
    if not 1 <= len(palette) <= 64:
        raise ValueError('Expected 1..64 palette entries')
    palette += [0xfff] * (64-len(palette))
    name = scene_font_name(scene)
    stat = (DEFAULT_FONT.parent / name).stat()
    font = cached_font(name, (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size))
    curves, glyphs, ids, dictionary = [[0]], [], [], []
    curve_keys, glyph_keys, row_keys = {(): 0}, {}, {}
    halfwords = 0
    primitives = []

    def layer(raw):
        c = layer_ids[raw['layerId']] if 'layerId' in raw else raw['layer']
        if not isinstance(c, int) or not 1 <= c < 64:
            raise ValueError('Invalid primitive layer')
        return c

    def resource(i, c):
        return ((i & 0x300) << 6) | (c << 8) | (i & 255)

    def shape(x, y, w, h, c, offsets=(), corners=0):
        if w <= 0 or h <= 0:
            return
        if offsets not in curve_keys:
            if len(curves) >= 1024:
                raise ValueError('Curve capacity exceeded')
            curve_keys[offsets] = len(curves)
            curves.append([len(offsets), *offsets])
        primitives.append((y, x, [0x8000 | x, resource(curve_keys[offsets], c), (corners << 12) | w, h]))

    def bitmap_row(bits, w):
        nonlocal halfwords
        wide = w > 16
        key = (wide, bits)
        if key not in row_keys:
            if wide and halfwords % 2:
                halfwords += 1
            i = halfwords
            halfwords += 2 if wide else 1
            if halfwords > 65536:
                raise ValueError('Bitmap dictionary capacity exceeded')
            row_keys[key] = i
            while len(dictionary) <= i // 2:
                dictionary.append(0)
            dictionary[i // 2] |= bits << (16 * (i % 2))
        return row_keys[key]

    def glyph(x, y, w, rows, c):
        key = (w, rows)
        if key not in glyph_keys:
            if len(glyphs) >= 1024 or len(ids)+len(rows) > 65536:
                raise ValueError('Glyph resource capacity exceeded')
            glyph_keys[key] = len(glyphs)
            glyphs.append(((len(rows) & 31) << 24) | ((w & 31) << 16) | len(ids))
            ids.extend(bitmap_row(bits, w) for bits in rows)
        primitives.append((y, x, [0x4000 | x, resource(glyph_keys[key], c)]))

    for raw in scene.get('shapes', []):
        c = layer(raw)
        r = normalize_rect(dict(raw, layer=c))
        x, y, w, h = (r[k] for k in ('x', 'y', 'w', 'h'))
        left, top = max(0, -x), max(0, -y)
        right, bottom = min(w, width-x), min(h, height-y)
        if left >= right or top >= bottom:
            continue
        for dx, dy, sw, sh, offsets, corners in rect_pieces(
                w, h, tuple(r['radii']), left, top, right, bottom):
            shape(x+dx, y+dy, sw, sh, c, offsets, corners)

    for raw in scene.get('texts', []):
        spec = normalize_text(dict(raw, layer=layer(raw)))
        if not spec['w'] or not spec['h']:
            continue
        data = TextSource.create(spec, scene.get('textBuffers', {})).data
        for line, placements in enumerate(text_layout(font, data, spec['w'])):
            y = spec['y'] + line*font.line_height
            top, bottom = max(0, y), min(height, spec['y']+spec['h'], y+font.line_height)
            if y >= min(height, spec['y']+spec['h']):
                break
            if top >= bottom:
                continue
            for gid, origin, w in placements:
                x = spec['x'] + origin
                left, right = max(0, spec['x'], x), min(width, spec['x']+spec['w'], x+w)
                if left >= right:
                    continue
                cropped = cropped_glyph(font, gid, left-x, right-x, top-y, bottom-y)
                if cropped is not None:
                    dx, dy, gw, rows = cropped
                    glyph(left+dx, top+dy, gw, rows, spec['layer'])

    primitives.sort(key=lambda p: (p[0], p[1]))
    program, i = [], 0
    while i < len(primitives):
        y, g, s, start = primitives[i][0], 0, 0, i
        while i < len(primitives) and primitives[i][0] == y:
            is_glyph = len(primitives[i][2]) == 2
            if (is_glyph and g == 1023) or (not is_glyph and s == 255):
                break
            g += int(is_glyph)
            s += int(not is_glyph)
            i += 1
        program.extend([y | ((g & 0x300) << 3), ((g & 255) << 8) | s])
        for _, _, words in primitives[start:i]:
            program.extend(words)
    return dict(width=width, height=height, palette=palette, program=program,
                curves=curves, glyphs=glyphs, bitmapRowIds=ids, bitmapRows=dictionary,
                shapeCount=sum(len(p[2]) == 4 for p in primitives),
                glyphCount=sum(len(p[2]) == 2 for p in primitives))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene', type=Path)
    parser.add_argument('-o', '--output', type=Path)
    args = parser.parse_args()
    result = json.dumps(translate(json.loads(sys.stdin.read() if str(args.scene) == '-' else args.scene.read_text())), separators=(',', ':'))
    if args.output:
        args.output.write_text(result+'\n')
    else:
        print(result)
