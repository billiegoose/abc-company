#!/usr/bin/env python3
"""Reproduce the ChiKareGo2 RFV2 and matching browser font assets offline."""
import argparse
import hashlib
import json
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.ttLib import newTable
from fontTools.ttLib.tables.ttProgram import Program
from PIL import Image

from src.v2 import compile_rows, image_bytes
from src.v2_tools import FontImage
from src.web_font import glyph_from_bitmap, glyph_name, supported_characters_text

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'sources/chikarego2/bitmap.json'
SOURCE_SHA256 = '226f67b2782d053ba78fae1ba1c6eecaa799342affe3c66158f5c936871b4280'
FAMILY = 'ChiKareGo2 RFV2'
STEM = 'ChiKareGo2-RFV2'
SPACING = 2
HEIGHT = 16
UNITS = 64
MISSING_ALIAS = 0xe000
# Original art is 16 rows, with a two-column origin offset. Preserve its
# pixel size and retain its native 16-row line cell.
# The synthetic fallback also supplies an explicit white square in U+25xx,
# required by the production two-page packed renderer.
BOX = [0]*3 + [124] + [68]*7 + [124] + [0]*4


def source_rows(path=SOURCE):
    data = json.loads(path.read_text(encoding='utf-8'))
    canonical = json.dumps(data, sort_keys=True, separators=(',', ':')).encode()
    if hashlib.sha256(canonical).hexdigest() != SOURCE_SHA256:
        raise ValueError('Unexpected ChiKareGo2 source checksum')
    return {int(cp): rows for cp, rows in data.items()}


def glyphs_from_source(source):
    # The qualified packed implementation accepts only U+00xx and U+25xx.
    # Keep the unmodified complete upstream source, including the two omitted
    # glyphs, but publish identical character coverage for web and FPGA.
    raw = {0: BOX, 32: [0]*16, 0x25a1: BOX,
           **{cp: rows for cp, rows in source.items() if cp < 256}}
    glyphs = {}
    for cp, bitmap in sorted(raw.items()):
        if len(bitmap) != 16 or any(not 0 <= r < 65536 or r & 3 for r in bitmap):
            raise ValueError(f'Invalid source bitmap U+{cp:04X}')
        rows = [r >> 2 for r in bitmap]
        width = max(r.bit_length() for r in rows) or 3
        if width > 21:
            raise ValueError(f'Glyph too wide U+{cp:04X}')
        glyphs[cp] = (width, tuple(rows))
    return glyphs


def compile_rfv2(glyphs):
    patterns, ids, records = [0], {0: 0}, []
    for cp, (width, rows) in sorted(glyphs.items()):
        # Round vertical bounds outward to even rows. This merges crop classes
        # without modifying pixels and fits the complete Latin-1 repertoire.
        top = next((y for y, row in enumerate(rows) if row), 0) // 2 * 2
        end = (max((y+1 for y, row in enumerate(rows) if row), default=0)+1)//2*2
        stream = []
        for row in rows[top:end]:
            if row not in ids:
                ids[row] = len(patterns)
                patterns.append(row)
            stream.append(ids[row])
        records.append((cp, cp, width | (top << 15), tuple(stream)))
    binary = image_bytes(compile_rows(records, patterns, [0], 1, 1, SPACING))
    decoded = FontImage(binary)
    assert set(decoded.mapping) == set(glyphs) - {0}
    for cp, (width, rows) in glyphs.items():
        gid = decoded.mapping.get(cp, 0)
        assert decoded.rows[gid] == rows + (0,)*(32-HEIGHT)
        assert decoded.advance(gid, 0, decoded.spacing) == width + SPACING
    return binary


def build_web(glyphs):
    names = {cp: glyph_name(cp) if cp else '.notdef' for cp in glyphs}
    builder = FontBuilder(HEIGHT * UNITS, isTTF=True)
    builder.setupGlyphOrder(list(names.values()))
    # A private mapped alias prevents browser system-font fallback when the UI
    # intentionally substitutes unsupported characters, as with Anana.
    builder.setupCharacterMap({**{cp: name for cp, name in names.items() if cp},
                               MISSING_ALIAS: names[0x25a1]})
    outlines, metrics = {}, {}
    for cp, (width, rows) in glyphs.items():
        image = Image.new('RGBA', (width, HEIGHT))
        for y, row in enumerate(rows):
            for x in range(width):
                if row & (1 << x):
                    image.putpixel((x, y), (255, 255, 255, 255))
        name = names[cp]
        outlines[name] = glyph_from_bitmap(image)
        bearing = (image.getchannel('A').getbbox() or (0, 0, 0, 0))[0]
        metrics[name] = ((width + SPACING)*UNITS, bearing*UNITS)
    builder.setupGlyf(outlines)
    builder.setupHorizontalMetrics(metrics)
    builder.setupHorizontalHeader(ascent=HEIGHT*UNITS, descent=0, lineGap=0)
    builder.setupNameTable({'familyName': FAMILY, 'styleName': 'Regular',
        'fullName': FAMILY, 'psName': STEM, 'uniqueFontIdentifier': STEM+'-1.000',
        'version': 'Version 1.000', 'copyright': 'Original ChiKareGo2 by Giles Booth; Creative Commons Attribution',
        'licenseDescription': 'Creative Commons Attribution (version unspecified by upstream gallery); adapted for ANANA RFV2.',
        'designer': 'Giles Booth',
        'designerURL': 'https://www.pentacom.jp/pentacom/bitfontmaker2/gallery/?id=3780'})
    builder.setupOS2(version=4, sTypoAscender=HEIGHT*UNITS, sTypoDescender=0,
                     sTypoLineGap=0, usWinAscent=HEIGHT*UNITS, usWinDescent=0,
                     fsSelection=0xc0)
    builder.setupPost()
    builder.setupMaxp()
    # Fixed timestamp for byte-reproducible exports (2026-12-01 UTC).
    builder.setupHead(unitsPerEm=HEIGHT*UNITS, created=3878928000, modified=3878928000)
    # A native no-op font program prevents FreeType from inventing automatic
    # hints that move the accent pixels on this integer-grid artwork.
    builder.font['fpgm'] = newTable('fpgm')
    builder.font['fpgm'].program = Program()
    builder.font['fpgm'].program.fromAssembly(['SVTCA[0]'])
    builder.font.recalcTimestamp = False
    return builder.font


def generate(directory):
    directory.mkdir(parents=True, exist_ok=True)
    glyphs = glyphs_from_source(source_rows())
    binary = compile_rfv2(glyphs)
    (directory / f'{STEM}-v2.bin').write_bytes(binary)
    font = build_web(glyphs)
    for extension in ('ttf', 'woff2'):
        font.flavor = None if extension == 'ttf' else extension
        font.save(directory / f'{STEM}.{extension}')
    css = f'''/* ChiKareGo2 by Giles Booth; Creative Commons Attribution. RFV2 adaptation. */
@font-face {{
  font-family: "{FAMILY}";
  src: url("./{STEM}.woff2") format("woff2"),
       url("./{STEM}.ttf") format("truetype");
  font-style: normal;
  font-weight: 400;
  font-display: swap;
}}
.chikarego2-rfv2 {{
  font-family: "{FAMILY}";
  font-size: {HEIGHT}px;
  line-height: {HEIGHT}px;
  font-weight: 400;
  font-synthesis: none;
  letter-spacing: 0;
  white-space: pre-wrap;
}}
'''
    (directory / 'chikarego2-rfv2.css').write_text(css, encoding='utf-8')
    manifest = supported_characters_text(glyphs).replace('# Anana supported', '# ChiKareGo2 RFV2 supported')
    (directory / 'chikarego2-supported-characters.txt').write_text(manifest, encoding='utf-8')
    print(f'{len(glyphs)-1} mapped glyphs; {FontImage(binary).header[4]}/4096 payload bytes')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'exports')
    generate(parser.parse_args().output_dir)


if __name__ == '__main__':
    main()
