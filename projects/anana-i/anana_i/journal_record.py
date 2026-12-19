# pyright: reportInvalidTypeForm=none
"""Strict MFS1 record primitives, separate from legacy fixed-name readers."""
from pypeline import *
from anana_i.channels import uint128_t, uint256_t
from hardware.mini_filesystem import crc32_byte, uint512_t

INDEX = 0x240000
SLOTS = 1020
PROTECTED = tuple(int.from_bytes(n.ljust(32, b'\xff'), 'little') for n in
                  (b'@anana-capabilities-v1', b'@anana-authority-v2'))


@hw_func
def protected_name(name: uint256_t) -> uint1_t:
    return (name == uint256_t(PROTECTED[0])) | (name == uint256_t(PROTECTED[1]))


@hw_func
def padded_name(name: uint256_t, length: uint8_t) -> uint256_t:
    out: uint256_t = 0
    for i in range(32):
        b: uint8_t = uint8_t(name >> (i * 8)) if i < length else uint8_t(255)
        out = out | (uint256_t(b) << (i * 8))
    return out


@hw_func
def extent_ok(start: uint24_t, size: uint24_t) -> uint1_t:
    end: uint32_t = uint32_t(start) + uint32_t(size)
    return ((start >= 0x220000) & (start < 0x240000) & (end <= 0x240000)) | ((start >= 0x250000) & (start < 0x400000) & (end <= 0x400000))


@hw_func
def overlap(a: uint512_t, b: uint512_t) -> uint1_t:
    sa: uint32_t = uint32_t(a[159:136])
    sb: uint32_t = uint32_t(b[159:136])
    na: uint32_t = uint32_t(a[183:160])
    nb: uint32_t = uint32_t(b[183:160])
    return (na != 0) & (nb != 0) & (sa < sb + nb) & (sb < sa + na)


@struct
class validation_t(NamedTuple):
    crc: uint32_t
    good: uint1_t
    left: uint3_t
    low: uint8_t
    high: uint8_t


@hw_func
def validate_byte(s: validation_t, b: uint8_t, pos: uint6_t, n: uint8_t) -> validation_t:
    out: validation_t = s
    if pos < 58:
        out.crc = crc32_byte(s.crc, b)
    if (pos >= 23) & (pos < 55):
        if pos - 23 >= n:
            out.good = s.good & (b == 255)
        elif s.left != 0:
            out.good = s.good & (b >= s.low) & (b <= s.high)
            out.left = s.left - 1
            out.low = 128
            out.high = 191
        elif (b == 0) | (b >= 128):
            out.low = 128
            out.high = 191
            if (b >= 194) & (b <= 223):
                out.left = 1
            elif (b >= 224) & (b <= 239):
                out.left = 2
                out.low = 160 if b == 224 else 128
                out.high = 159 if b == 237 else 191
            elif (b >= 240) & (b <= 244):
                out.left = 3
                out.low = 144 if b == 240 else 128
                out.high = 143 if b == 244 else 191
            else:
                out.good = 0
    return out


@hw_func
def valid_record(raw: uint512_t, s: validation_t) -> uint1_t:
    status: uint8_t = raw[503:496]
    return s.good & (s.left == 0) & (raw[447:440] <= 32) & (raw[7:0] != 255) & (raw[463:448] == 65535) & ((status == 255) | (status == 253) | (status == 254)) & (raw[495:464] == ~s.crc) & extent_ok(raw[159:136], raw[183:160])
