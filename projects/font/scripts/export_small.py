#!/usr/bin/env python3
"""Publish the native 21-row Anana Regular Small from editable artwork."""
import copy
from hashlib import sha256
from pathlib import Path
import tempfile
from fontTools.ttLib import TTFont
from src.pipeline import generate
from src.v2_tools import FontImage

ROOT = Path(__file__).resolve().parents[1]
STEM = 'Anana-Regular-Small'
FAMILY = 'Anana Regular Small'
HEIGHT = 21
SENTINEL = 0xe000


def export_small(directory=ROOT/'exports'):
    directory = Path(directory)
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        prepared, _ = generate(ROOT/'sources/anana/Anana Regular Small.aseprite', work,
                               formats=('v2', 'ttf', 'woff2'), spacing=3,
                               kerning_slack=2, widen_pairs=True)
        assert {glyph.height for glyph in prepared.glyphs.values()} == {HEIGHT}
        wire = FontImage((work/'Anana-Regular-v2.bin').read_bytes())
        assert set(wire.mapping) == set(prepared.glyphs)-{0}
        for cp, bitmap in prepared.glyphs.items():
            gid = wire.mapping.get(cp, 0)
            rows = tuple(sum(bool(bitmap.getpixel((x,y))[3]) << x for x in range(bitmap.width))
                         for y in range(HEIGHT))
            assert wire.rows[gid] == rows + (0,)*(32-HEIGHT)
        outputs = {f'{STEM}-v2.bin': (work/'Anana-Regular-v2.bin').read_bytes()}
        font = TTFont(work/'Anana-Regular.ttf')
        assert set(font.getBestCmap()) == set(wire.mapping)
        assert font['head'].unitsPerEm == HEIGHT*64
        # Map the actual missing glyph directly, retaining all contextual
        # substitutions and advances of the prepared Anana font.
        missing = 'AnanaMissing'
        order = list(font.getGlyphOrder())+[missing]
        font['glyf'][missing] = copy.deepcopy(font['glyf']['.notdef'])
        font['hmtx'].metrics[missing] = font['hmtx'].metrics['.notdef']
        font.setGlyphOrder(order)
        font['glyf'].glyphOrder = order
        font['maxp'].numGlyphs = len(order)
        for table in font['cmap'].tables:
            if table.isUnicode():
                table.cmap[SENTINEL] = missing
        for record in font['name'].names:
            values = {1: FAMILY, 3: STEM+'-1.000', 4: FAMILY, 6: STEM, 16: FAMILY}
            if record.nameID in values:
                record.string = values[record.nameID].encode(record.getEncoding())
        font['hhea'].lineGap = font['OS/2'].sTypoLineGap = 0
        font['head'].created = font['head'].modified = 3879273600
        font.recalcTimestamp = False
        for ext in ('ttf','woff2'):
            font.flavor = None if ext == 'ttf' else ext
            path = work/f'{STEM}.{ext}'
            font.save(path)
            outputs[path.name] = path.read_bytes()
            with TTFont(path) as check:
                assert set(check.getBestCmap()) == set(wire.mapping)|{SENTINEL}
        css = (work/'anana-regular.css').read_text().replace('Anana-Regular',STEM).replace('"Anana"',f'"{FAMILY}"').replace('anana-regular','anana-regular-small').replace('32px','21px')
        css = css.replace('1.125; /* Source height 21px + renderer line gap 4px. */','21px;')
        css = css.replace(f'"{FAMILY}", monospace', f'"{FAMILY}"')
        for ext in ('ttf','woff2'):
            name = f'{STEM}.{ext}'
            css = css.replace('./'+name,'./'+name+'?v='+sha256(outputs[name]).hexdigest()[:12])
        outputs['anana-regular-small.css'] = css.encode()
        outputs['anana-regular-small-supported-characters.txt'] = (work/'supported-characters.txt').read_bytes()
        directory.mkdir(parents=True,exist_ok=True)
        for name, data in outputs.items():
            (directory/name).write_bytes(data)
        print(f'{len(wire.mapping)} mapped glyphs; {wire.header[4]}/4096 payload bytes')


if __name__ == '__main__':
    export_small()
