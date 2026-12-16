#!/usr/bin/env python3
"""Publish shared browser font variants with an explicit missing-glyph alias."""
from pathlib import Path
from hashlib import sha256
import copy
import shutil
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'dist'
DEST = ROOT / 'exports'
SENTINEL = 0xE000


def export_preview():
    lines = (SOURCE / 'supported-characters.txt').read_text(encoding='utf-8').splitlines()
    codes = []
    for line in lines:
        if line.startswith('U+'):
            code = int(line.split('\t', 1)[0][2:], 16)
            codes.append(code)
    if not codes or len(set(codes)) != len(codes) or SENTINEL in codes:
        raise ValueError('Unexpected supported-codepoint manifest; inspect updated font')
    DEST.mkdir(exist_ok=True)
    for name in ('Anana-Regular.ttf', 'Anana-Regular.woff2'):
        file = DEST / name
        shutil.copyfile(SOURCE / name, file)
        font = TTFont(file)
        source_codes = set(font.getBestCmap())
        if set(codes) != source_codes:
            raise ValueError(f'{name}: manifest differs from actual font cmap')
        if font['glyf']['.notdef'].numberOfContours == 0:
            raise ValueError(f'{name}: source font has no .notdef artwork')
        missing = 'AnanaMissing'
        if missing in font.getGlyphOrder():
            raise ValueError(f'{name}: reserved internal glyph name already in source')
        original_order = list(font.getGlyphOrder())
        font['glyf'][missing] = copy.deepcopy(font['glyf']['.notdef'])
        font['hmtx'].metrics[missing] = font['hmtx'].metrics['.notdef']
        updated_order = original_order + [missing]
        font.setGlyphOrder(updated_order)
        # glyf caches its own ordering independently of TTFont's glyph order.
        font['glyf'].glyphOrder = updated_order
        font['maxp'].numGlyphs = len(updated_order)
        for table in font['cmap'].tables:
            if table.isUnicode():
                table.cmap[SENTINEL] = missing
        print(f'{name}: glyphOrder={len(updated_order)}, glyphDict={len(font["glyf"].glyphs)}, duplicateNames={len(updated_order) - len(set(updated_order))}')
        assert len(updated_order)==len(font['glyf'].glyphs)==len(set(updated_order))
        font.save(file)
        font.close()
        verify = TTFont(file)
        assert set(verify.getBestCmap()) == source_codes | {SENTINEL}
        assert verify['glyf'][verify.getBestCmap()[SENTINEL]].numberOfContours > 0
        verify.close()
        print('Updated', file.relative_to(DEST), 'with mapped internal missing-glyph outline')
    shutil.copyfile(SOURCE / 'supported-characters.txt', DEST / 'supported-characters.txt')
    css = (SOURCE / 'anana-regular.css').read_text(encoding='utf-8')
    for name in ('Anana-Regular.ttf', 'Anana-Regular.woff2'):
        digest = sha256((DEST / name).read_bytes()).hexdigest()[:12]
        css = css.replace(f'./{name}', f'./{name}?v={digest}')
    css = css.replace('"Anana", monospace', '"Anana"')
    (DEST / 'anana-regular.css').write_text(css, encoding='utf-8')
    css_version = sha256(css.encode('utf-8')).hexdigest()[:12]
    return codes, css_version


if __name__ == '__main__':
    export_preview()
