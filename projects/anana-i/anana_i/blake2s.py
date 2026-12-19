# pyright: reportInvalidTypeForm=none
"""BLAKE2s-128 compression, one G mixing operation per clock in the journal engine.

Little-endian words, digest size parameter 16 (not truncated BLAKE2s-256).
The caller supplies zero-padded final blocks and cumulative byte count.
"""
from pypeline import *
from anana_i.channels import uint256_t
from hardware.mini_filesystem import uint512_t

IV = (0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19)
IV_PACKED = sum(word << (32*i) for i, word in enumerate(IV))
INITIAL = IV_PACKED ^ 0x01010010
SIGMA = (
    (0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15),
    (14,10,4,8,9,15,13,6,1,12,0,2,11,7,5,3),
    (11,8,12,0,5,2,15,13,10,14,3,6,7,1,9,4),
    (7,9,3,1,13,12,11,14,2,6,5,10,4,0,15,8),
    (9,0,5,7,2,4,10,15,14,1,11,12,6,8,3,13),
    (2,12,6,10,0,11,8,3,4,13,7,5,15,14,1,9),
    (12,5,1,15,14,13,4,10,0,7,6,3,9,2,8,11),
    (13,11,7,14,12,1,3,9,5,0,15,4,8,6,2,10),
    (6,15,14,9,11,3,0,8,12,2,13,7,1,4,10,5),
    (10,2,8,4,7,6,1,5,15,11,9,14,3,12,13,0),
)


@struct
class mix_t(NamedTuple):
    a: uint32_t
    b: uint32_t
    c: uint32_t
    d: uint32_t


@hw_func
def mix(a: uint32_t, b: uint32_t, c: uint32_t, d: uint32_t, x: uint32_t, y: uint32_t) -> mix_t:
    a1: uint32_t = a + b + x
    d1: uint32_t = d ^ a1
    d2: uint32_t = (d1 >> 16) | (d1 << 16)
    c1: uint32_t = c + d2
    b1: uint32_t = b ^ c1
    b2: uint32_t = (b1 >> 12) | (b1 << 20)
    a2: uint32_t = a1 + b2 + y
    d3: uint32_t = d2 ^ a2
    d4: uint32_t = (d3 >> 8) | (d3 << 24)
    c2: uint32_t = c1 + d4
    b3: uint32_t = b2 ^ c2
    return mix_t(a=a2, b=(b3 >> 7) | (b3 << 25), c=c2, d=d4)


@hw_func
def initialize(h: uint256_t, count: uint32_t, final: uint1_t) -> uint512_t:
    upper: uint256_t = uint256_t(IV_PACKED) ^ (uint256_t(count) << 128)
    if final:
        upper = upper ^ (uint256_t(0xffffffff) << 192)
    return uint512_t(h) | (uint512_t(upper) << 256)


SIGMA_PACKED = tuple(sum(word << (4*i) for i,word in enumerate(row)) for row in SIGMA)


@hw_func
def compress_step(state: uint512_t, block: uint512_t, rnd: uint4_t, step: uint3_t) -> uint512_t:
    # Eight G operations in each of ten rounds, with one datapath shared.
    perm: uint64_t = 0
    for r in range(10):
        if rnd == r:
            perm = uint64_t(SIGMA_PACKED[r])
    pair: uint8_t = uint8_t(perm >> (uint6_t(step) << 3))
    ia: uint4_t = uint4_t(step & 3)
    ib: uint4_t = 4 + uint4_t(step & 3)
    ic: uint4_t = 8 + uint4_t(step & 3)
    id: uint4_t = 12 + uint4_t(step & 3)
    if step >= 4:
        ib = 4 + uint4_t((step + 1) & 3)
        ic = 8 + uint4_t((step + 2) & 3)
        id = 12 + uint4_t((step + 3) & 3)
    a: uint32_t = 0
    b: uint32_t = 0
    c: uint32_t = 0
    d: uint32_t = 0
    x: uint32_t = 0
    y: uint32_t = 0
    for i in range(16):
        word: uint32_t = uint32_t(state >> (32*i))
        message: uint32_t = uint32_t(block >> (32*i))
        if ia == i: a = word
        if ib == i: b = word
        if ic == i: c = word
        if id == i: d = word
        if pair[3:0] == i: x = message
        if pair[7:4] == i: y = message
    g = mix(a,b,c,d,x,y)
    out: uint512_t = 0
    for i in range(16):
        word: uint32_t = uint32_t(state >> (32*i))
        if ia == i: word = g.a
        elif ib == i: word = g.b
        elif ic == i: word = g.c
        elif id == i: word = g.d
        out = out | (uint512_t(word) << (32*i))
    return out


@hw_func
def fold(h: uint256_t, v: uint512_t) -> uint256_t:
    return h ^ uint256_t(v) ^ uint256_t(v >> 256)
