#!/usr/bin/env python3
"""Update raster preview coverage and stylesheet version from the shared font project."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from compiler.workspace import font_root
sys.path.insert(0, str(font_root()))
from export_preview import export_preview, SENTINEL


def main():
    codes, css_version = export_preview()
    modules = [
        '// Generated from projects/font/dist/supported-characters.txt.',
        '// U+E000 is a private internal missing-glyph alias, NOT a supported character.',
        'export const ANANA_MISSING_CODEPOINT = 0xE000;',
        'export const ANANA_SUPPORTED_CODEPOINTS = new Set([',
    ]
    for index in range(0, len(codes), 12):
        modules.append('  ' + ', '.join(f'0x{code:04X}' for code in codes[index:index+12]) + ',')
    modules.extend([']);', ''])
    (ROOT / 'shared/anana-supported-characters.js').write_text('\n'.join(modules), encoding='utf-8')
    index = ROOT / 'browser/index.html'
    page = index.read_text(encoding='utf-8')
    pattern = r'((?:\./|/)?fonts/anana-regular\.css)(?:\?v=[a-f0-9]+)?'
    next_page, replaced = re.subn(pattern, lambda match: match.group(1) + '?v=' + css_version, page)
    if replaced != 1:
        raise ValueError('Expected one font stylesheet reference in index.html')
    index.write_text(next_page, encoding='utf-8')
    print(f'Synced {len(codes)} public codepoints, reserved sentinel U+{SENTINEL:04X}; css version {css_version}')


if __name__ == '__main__':
    main()
