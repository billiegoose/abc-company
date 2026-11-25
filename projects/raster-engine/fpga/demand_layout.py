"""Canonical stream of the RFV2 fields that determine visual-line ranges."""

LAYOUT_SEED = 0x811c9dc5
LAYOUT_STEP = 0x9e3779b9


def font_layout_signature(font):
    h, payload = font.header, font.payload
    glyphs, spacing = h[10], h[14]
    overlay, local_page = h[25], h[27]
    first, count = overlay & 255, overlay >> 8
    direct_count = local_page >> 8
    base = (h[26] >> 16) & 1023
    if (h[15] != 2 or (h[24] & 0x0400ffff) != 0x04000000
            or (h[26] & 0x0400ffff) != 0x25 or direct_count > 15
            or ((h[24] >> 16) & 1023) != h[9] or h[13] < 256
            or h[5]+glyphs > h[6] or h[6]+(h[11]+1)//2 > h[7]
            or h[7]+(h[12]+3)//4 > h[8] or h[8]+128 > h[9]
            or h[9]+h[13] > base):
        raise ValueError('Demand text requires RFV2 with the supported packed two-page layout')
    words = [word >> 16 & 0x7fff for word in font.metadata]
    words.extend(payload[h[8]:h[8]+128])
    for word in payload[h[9]:h[9]+256]:
        local = (word >> 21) & 255
        words.append(first+local if local < count else 0)
    for word in payload[base:base+64]:
        canonical = 0
        for i in range(4):
            local = word >> (8*i) & 255
            if local < direct_count:
                canonical |= ((local_page & 255)+local) << (8*i)
        words.append(canonical)
    signature = LAYOUT_SEED
    for word in (*words, glyphs, spacing):
        signature = layout_step(signature, word)
    return signature


def layout_step(signature, word):
    value = (signature << 5 | signature >> 27) & 0xffffffff
    return ((value ^ word) + LAYOUT_STEP) & 0xffffffff
