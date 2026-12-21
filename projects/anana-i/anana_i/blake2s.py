# pyright: reportInvalidTypeForm=none
"""BLAKE2s-128 compression, one G mixing operation per clock in the journal engine.

Little-endian words, digest size parameter 16 (not truncated BLAKE2s-256).
The caller supplies zero-padded final blocks and cumulative byte count.
"""
from pypeline import *
from anana_i.channels import uint128_t, uint256_t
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


@struct
class compression_t(NamedTuple):
    done: uint1_t
    chaining: uint256_t


@struct
class lanes_t(NamedTuple):
    a: uint2_t
    b: uint2_t
    c: uint2_t
    d: uint2_t


@hw_func
def lanes(step: uint3_t) -> lanes_t:
    i: uint2_t = uint2_t(step)
    selected = lanes_t(a=i, b=i, c=i, d=i)
    if step[2:2]:
        selected = lanes_t(a=i, b=uint2_t(i+1), c=uint2_t(i+2), d=uint2_t(i+3))
    return selected


@hw_func
def message_pair(rnd: uint4_t, step: uint3_t) -> uint8_t:
    perm: uint64_t = 0
    for r in range(10):
        if rnd == r:
            perm = uint64_t(SIGMA_PACKED[r])
    return uint8_t(perm >> (uint6_t(step) << 3))


@hw_func
def select_words(v: uint512_t, ix: lanes_t) -> mix_t:
    return mix_t(a=uint32_t(uint128_t(v) >> (uint7_t(ix.a) << 5)),
                 b=uint32_t(uint128_t(v >> 128) >> (uint7_t(ix.b) << 5)),
                 c=uint32_t(uint128_t(v >> 256) >> (uint7_t(ix.c) << 5)),
                 d=uint32_t(uint128_t(v >> 384) >> (uint7_t(ix.d) << 5)))


@hw_func
def replace_bank(bank: uint128_t, ix: uint2_t, value: uint32_t) -> uint128_t:
    out: uint128_t = 0
    for i in range(4):
        w: uint32_t = uint32_t(bank >> (32*i))
        if ix == i:
            w = value
        out = out | (uint128_t(w) << (32*i))
    return out


@hw_func
def replace_words(v: uint512_t, ix: lanes_t, g: mix_t) -> uint512_t:
    return (uint512_t(replace_bank(uint128_t(v), ix.a, g.a)) |
            (uint512_t(replace_bank(uint128_t(v >> 128), ix.b, g.b)) << 128) |
            (uint512_t(replace_bank(uint128_t(v >> 256), ix.c, g.c)) << 256) |
            (uint512_t(replace_bank(uint128_t(v >> 384), ix.d, g.d)) << 384))


def make_compressor():
    """One block at a time. Start only when idle; block and chaining remain
    immutable until the one-cycle done offer. Reset abandons private work.
    Nine clocks/G (select indices, select words, six adds, writeback), then
    a separate fold offer. No flash, external authority, or blob storage.
    """
    @pipeline_latency(0)
    def compress(reset: uint1_t, start: uint1_t, block: uint512_t,
                 chaining: uint256_t, count: uint32_t, final: uint1_t) -> compression_t:
        phase: Reg[uint4_t] = 0
        p: uint4_t = phase
        rnd: Reg[uint4_t] = 0
        step: Reg[uint3_t] = 0
        pair: Reg[uint8_t] = 0
        ix: Reg[lanes_t]
        v: Reg[uint512_t] = 0
        a: Reg[uint32_t] = 0
        b: Reg[uint32_t] = 0
        c: Reg[uint32_t] = 0
        d: Reg[uint32_t] = 0
        x: Reg[uint32_t] = 0
        y: Reg[uint32_t] = 0
        result = compression_t(done=(p == 10) & (~reset), chaining=fold(chaining, v))
        # A single modular adder, selected before the add; never a G-wide
        # feedback chain. The rotate/XOR is wiring plus one XOR per bit.
        lhs: uint32_t = c if (p == 5) | (p == 8) else a
        rhs: uint32_t = b
        if p == 4:
            rhs = x
        elif p == 7:
            rhs = y
        elif (p == 5) | (p == 8):
            rhs = d
        total: uint32_t = lhs + rhs
        if p == 0:
            if start:
                v = initialize(chaining, count, final)
                rnd = 0
                step = 0
                phase = 1
        elif p == 1:
            pair = message_pair(rnd, step)
            ix = lanes(step)
            phase = 2
        elif p == 2:
            g = select_words(v, ix)
            a = g.a
            b = g.b
            c = g.c
            d = g.d
            x = uint32_t(block >> (uint9_t(pair[3:0]) << 5))
            y = uint32_t(block >> (uint9_t(pair[7:4]) << 5))
            phase = 3
        elif p == 3:
            a = total
            phase = 4
        elif p == 4:
            a = total
            dx: uint32_t = d ^ total
            d = (dx >> 16) | (dx << 16)
            phase = 5
        elif p == 5:
            c = total
            bx: uint32_t = b ^ total
            b = (bx >> 12) | (bx << 20)
            phase = 6
        elif p == 6:
            a = total
            phase = 7
        elif p == 7:
            a = total
            dx: uint32_t = d ^ total
            d = (dx >> 8) | (dx << 24)
            phase = 8
        elif p == 8:
            c = total
            bx: uint32_t = b ^ total
            b = (bx >> 7) | (bx << 25)
            phase = 9
        elif p == 9:
            v = replace_words(v, ix, mix_t(a=a, b=b, c=c, d=d))
            phase = 1
            if step == 7:
                step = 0
                if rnd == 9:
                    phase = 10
                else:
                    rnd = rnd + 1
            else:
                step = step + 1
        else:
            phase = 0
        if reset:
            phase = 0
        return result

    return compress
