# pyright: reportInvalidTypeForm=none
"""Seven-segment glyphs. Bit 0 is A, bit 6 is G, and a 1 lights a segment."""

from pypeline import hw_func, uint4_t, uint7_t, uint8_t


@hw_func
def hex_to_segments(nibble: uint4_t) -> uint7_t:
    """Decode any nibble as one hexadecimal digit."""
    patterns: uint7_t[16] = [0x3f, 0x06, 0x5b, 0x4f, 0x66, 0x6d, 0x7d, 0x07,
                             0x7f, 0x6f, 0x77, 0x7c, 0x39, 0x5e, 0x79, 0x71]
    return patterns[nibble]


@hw_func
def bcd_to_segments(nibble: uint4_t) -> uint7_t:
    """Decode one decimal digit, blanking values outside 0–9."""
    segments: uint7_t = 0
    if nibble < 10:
        segments = hex_to_segments(nibble)
    return segments


@hw_func
def ascii_to_segments(ch: uint8_t) -> uint7_t:
    """Map an ASCII byte to the e-reader’s seven-segment glyph."""
    # Accept ordinary text files: render ASCII lower-case as upper-case and
    # common whitespace controls as a blank.
    if ch >= 97 and ch <= 122:
        ch = ch - uint8_t(32)
    elif ch == 9 or ch == 10 or ch == 13:
        ch = uint8_t(32)

    # Active-low abcdefg. Lower-case-looking approximations are intentional for
    # letters that a seven-segment display cannot represent cleanly.
    s: uint7_t = 127
    if ch == 32: s = 127       # space
    elif ch == 45: s = 63      # -
    elif ch == 48: s = 64
    elif ch == 49: s = 121
    elif ch == 50: s = 36
    elif ch == 51: s = 48
    elif ch == 52: s = 25
    elif ch == 53: s = 18
    elif ch == 54: s = 2
    elif ch == 55: s = 120
    elif ch == 56: s = 0
    elif ch == 57: s = 16
    elif ch == 65: s = 8       # A
    elif ch == 66: s = 3       # b
    elif ch == 67: s = 70      # C
    elif ch == 68: s = 33      # d
    elif ch == 69: s = 6       # E
    elif ch == 70: s = 14      # F
    elif ch == 71: s = 66      # G
    elif ch == 72: s = 9       # H
    elif ch == 73: s = 121     # I
    elif ch == 74: s = 97      # J
    elif ch == 75: s = 10      # K-ish
    elif ch == 76: s = 71      # L
    elif ch == 77: s = 42      # M-ish
    elif ch == 78: s = 43      # n
    elif ch == 79: s = 64      # O
    elif ch == 80: s = 12      # P
    elif ch == 81: s = 24      # q
    elif ch == 82: s = 47      # r
    elif ch == 83: s = 18      # S
    elif ch == 84: s = 7       # t
    elif ch == 85: s = 65      # U
    elif ch == 86: s = 99      # V-ish
    elif ch == 87: s = 85      # W-ish
    elif ch == 88: s = 9       # X-ish
    elif ch == 89: s = 17      # Y
    elif ch == 90: s = 36      # Z
    elif ch == 63: s = 44      # ?
    return ~s
