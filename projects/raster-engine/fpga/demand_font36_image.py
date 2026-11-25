"""Pack the shipped RFV2 font for the six-read timing experiment."""
from dataclasses import dataclass

from fpga.font_v2 import FontImage


@dataclass(frozen=True)
class PackedFont:
    words: tuple
    rows_base: int
    kerning_base: int
    patterns_base: int
    direct_map_base: int
    direct_first: int
    fallback_crop_high: int
    spacing: int


def pack_font(font: FontImage) -> PackedFont:
    header, payload = font.header, font.payload
    _, _, crop_base, rows_base, kern_base, patterns_base = header[4:10]
    glyph_count, _, row_bytes, pattern_count, spacing, pages = header[10:16]
    overlaid, overlay_page, direct, direct_page = header[24:28]
    direct_first = direct_page & 255
    direct_count = direct_page >> 8
    if (pages != 2 or overlaid & 0x0400ffff != 0x04000000
            or direct & 0x0400ffff != 0x0025 or not 1 <= direct_count <= 15
            or pattern_count < 256 or ((overlaid >> 16) & 1023) != patterns_base):
        raise ValueError('Timing probe expects an overlaid U+00xx and a narrow U+25xx map')

    crops = []
    descriptors = []
    for descriptor in font.metadata:
        crop_id = (descriptor >> 11) & 31
        crop = (payload[crop_base + crop_id // 2] >> (16 * (crop_id % 2))) & 0xfff
        crops.append(crop)
        # Preserve row base, kerning classes, width, and pattern bank.
        descriptors.append((descriptor & 0x7ff) | ((descriptor >> 16) << 11)
                           | ((crop & 0x1ff) << 27))
    rows = payload[rows_base:rows_base + (row_bytes + 3) // 4]
    kerning = payload[kern_base:kern_base + 128]
    pattern_mask = (1 << 21) - 1
    patterns = [word & pattern_mask for word in payload[patterns_base:patterns_base + pattern_count]]
    direct_map = [0] * 64
    for low in range(256):
        glyph = font.mapping.get(low, 0)
        patterns[low] |= (glyph << 21) | ((crops[glyph] >> 9) << 29)
        glyph = font.mapping.get(0x2500 | low, 0)
        # The reserved local ID 15 selects glyph zero.
        local = glyph - direct_first if glyph else 15
        token = local | ((crops[glyph] >> 9) << 4)
        direct_map[low // 4] |= token << (8 * (low % 4))

    packed_rows = glyph_count
    packed_kern = packed_rows + len(rows)
    packed_patterns = packed_kern + len(kerning)
    packed_direct = packed_patterns + len(patterns)
    if packed_direct + len(direct_map) > 1024:
        raise ValueError('Unexpected timing-probe font layout')
    return PackedFont(tuple(descriptors) + rows + kerning + tuple(patterns) + tuple(direct_map),
                      packed_rows, packed_kern, packed_patterns, packed_direct, direct_first,
                      crops[0] >> 9, spacing)
