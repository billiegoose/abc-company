# pyright: reportInvalidTypeForm=none
"""Byte-banked node memories: all payload stays on ordinary BRAM data lanes."""
from pypeline import *
from ram import make_ram

uint72_t = make_uint_t(72)


def _mix_byte_int(value):
    """Software equivalent used for BRAM initialization."""
    low = (value & 15).bit_count() & 1
    high = ((value >> 4) & 15).bit_count() & 1
    return (value ^ (15 if low else 0) ^ (240 if high else 0)) & 255


@hw_func
def _mix_byte(value: uint8_t) -> uint8_t:
    """Self-inverse even-nibble parity transform for edge BRAM payloads."""
    low: uint4_t = uint4_t(value)
    high: uint4_t = uint4_t(value >> 4)
    lp: uint1_t = low[0] ^ low[1] ^ low[2] ^ low[3]
    hp: uint1_t = high[0] ^ high[1] ^ high[2] ^ high[3]
    mask: uint8_t = ((uint8_t(lp) << 0) | (uint8_t(lp) << 1)
        | (uint8_t(lp) << 2) | (uint8_t(lp) << 3)
        | (uint8_t(hp) << 4) | (uint8_t(hp) << 5)
        | (uint8_t(hp) << 6) | (uint8_t(hp) << 7))
    return value ^ mask

@struct
class words64_t(NamedTuple):
    valid: uint1_t
    data: uint64_t


def make_words64(depth, init=None):
    address_t = make_uint_t((depth-1).bit_length())
    b0, _ = make_ram(uint8_t, depth, ports=('w', 'r'), read_latency=1,
        init=None if init is None else tuple(_mix_byte_int((w >> 0) & 255) for w in init))
    b1, _ = make_ram(uint8_t, depth, ports=('w', 'r'), read_latency=1,
        init=None if init is None else tuple(_mix_byte_int((w >> 8) & 255) for w in init))
    b2, _ = make_ram(uint8_t, depth, ports=('w', 'r'), read_latency=1,
        init=None if init is None else tuple(_mix_byte_int((w >> 16) & 255) for w in init))
    b3, _ = make_ram(uint8_t, depth, ports=('w', 'r'), read_latency=1,
        init=None if init is None else tuple(_mix_byte_int((w >> 24) & 255) for w in init))
    b4, _ = make_ram(uint8_t, depth, ports=('w', 'r'), read_latency=1,
        init=None if init is None else tuple(_mix_byte_int((w >> 32) & 255) for w in init))
    b5, _ = make_ram(uint8_t, depth, ports=('w', 'r'), read_latency=1,
        init=None if init is None else tuple(_mix_byte_int((w >> 40) & 255) for w in init))
    b6, _ = make_ram(uint8_t, depth, ports=('w', 'r'), read_latency=1,
        init=None if init is None else tuple(_mix_byte_int((w >> 48) & 255) for w in init))
    b7, _ = make_ram(uint8_t, depth, ports=('w', 'r'), read_latency=1,
        init=None if init is None else tuple(_mix_byte_int((w >> 56) & 255) for w in init))

    @hw_func
    def memory(write_address: address_t, write_data: uint64_t, write_enable: uint1_t,
               read_address: address_t, read_enable: uint1_t) -> words64_t:
        r0 = b0(b0.p0_in_t(addr=write_address, wr_data=_mix_byte(uint8_t(write_data >> 0)), wr_en=write_enable, valid=1),
                b0.p1_in_t(addr=read_address, valid=read_enable))
        r1 = b1(b1.p0_in_t(addr=write_address, wr_data=_mix_byte(uint8_t(write_data >> 8)), wr_en=write_enable, valid=1),
                b1.p1_in_t(addr=read_address, valid=read_enable))
        r2 = b2(b2.p0_in_t(addr=write_address, wr_data=_mix_byte(uint8_t(write_data >> 16)), wr_en=write_enable, valid=1),
                b2.p1_in_t(addr=read_address, valid=read_enable))
        r3 = b3(b3.p0_in_t(addr=write_address, wr_data=_mix_byte(uint8_t(write_data >> 24)), wr_en=write_enable, valid=1),
                b3.p1_in_t(addr=read_address, valid=read_enable))
        r4 = b4(b4.p0_in_t(addr=write_address, wr_data=_mix_byte(uint8_t(write_data >> 32)), wr_en=write_enable, valid=1),
                b4.p1_in_t(addr=read_address, valid=read_enable))
        r5 = b5(b5.p0_in_t(addr=write_address, wr_data=_mix_byte(uint8_t(write_data >> 40)), wr_en=write_enable, valid=1),
                b5.p1_in_t(addr=read_address, valid=read_enable))
        r6 = b6(b6.p0_in_t(addr=write_address, wr_data=_mix_byte(uint8_t(write_data >> 48)), wr_en=write_enable, valid=1),
                b6.p1_in_t(addr=read_address, valid=read_enable))
        r7 = b7(b7.p0_in_t(addr=write_address, wr_data=_mix_byte(uint8_t(write_data >> 56)), wr_en=write_enable, valid=1),
                b7.p1_in_t(addr=read_address, valid=read_enable))
        data: uint64_t = (uint64_t(_mix_byte(r0.p1.rd_data)) << 0) | (uint64_t(_mix_byte(r1.p1.rd_data)) << 8) | (uint64_t(_mix_byte(r2.p1.rd_data)) << 16) | (uint64_t(_mix_byte(r3.p1.rd_data)) << 24) | (uint64_t(_mix_byte(r4.p1.rd_data)) << 32) | (uint64_t(_mix_byte(r5.p1.rd_data)) << 40) | (uint64_t(_mix_byte(r6.p1.rd_data)) << 48) | (uint64_t(_mix_byte(r7.p1.rd_data)) << 56)
        return words64_t(valid=r0.p1.valid, data=data)
    return memory


@struct
class words72_t(NamedTuple):
    valid: uint1_t
    data: uint72_t


def make_words72(depth, init=None):
    address_t = make_uint_t((depth-1).bit_length())
    b0, _ = make_ram(uint8_t, depth, ports=('w', 'r'), read_latency=1,
        init=None if init is None else tuple((w >> 0) & 255 for w in init))
    b1, _ = make_ram(uint8_t, depth, ports=('w', 'r'), read_latency=1,
        init=None if init is None else tuple((w >> 8) & 255 for w in init))
    b2, _ = make_ram(uint8_t, depth, ports=('w', 'r'), read_latency=1,
        init=None if init is None else tuple((w >> 16) & 255 for w in init))
    b3, _ = make_ram(uint8_t, depth, ports=('w', 'r'), read_latency=1,
        init=None if init is None else tuple((w >> 24) & 255 for w in init))
    b4, _ = make_ram(uint8_t, depth, ports=('w', 'r'), read_latency=1,
        init=None if init is None else tuple((w >> 32) & 255 for w in init))
    b5, _ = make_ram(uint8_t, depth, ports=('w', 'r'), read_latency=1,
        init=None if init is None else tuple((w >> 40) & 255 for w in init))
    b6, _ = make_ram(uint8_t, depth, ports=('w', 'r'), read_latency=1,
        init=None if init is None else tuple((w >> 48) & 255 for w in init))
    b7, _ = make_ram(uint8_t, depth, ports=('w', 'r'), read_latency=1,
        init=None if init is None else tuple((w >> 56) & 255 for w in init))
    b8, _ = make_ram(uint8_t, depth, ports=('w', 'r'), read_latency=1,
        init=None if init is None else tuple((w >> 64) & 255 for w in init))

    @hw_func
    def memory(write_address: address_t, write_data: uint72_t, write_enable: uint1_t,
               read_address: address_t, read_enable: uint1_t) -> words72_t:
        r0 = b0(b0.p0_in_t(addr=write_address, wr_data=uint8_t(write_data >> 0), wr_en=write_enable, valid=1),
                b0.p1_in_t(addr=read_address, valid=read_enable))
        r1 = b1(b1.p0_in_t(addr=write_address, wr_data=uint8_t(write_data >> 8), wr_en=write_enable, valid=1),
                b1.p1_in_t(addr=read_address, valid=read_enable))
        r2 = b2(b2.p0_in_t(addr=write_address, wr_data=uint8_t(write_data >> 16), wr_en=write_enable, valid=1),
                b2.p1_in_t(addr=read_address, valid=read_enable))
        r3 = b3(b3.p0_in_t(addr=write_address, wr_data=uint8_t(write_data >> 24), wr_en=write_enable, valid=1),
                b3.p1_in_t(addr=read_address, valid=read_enable))
        r4 = b4(b4.p0_in_t(addr=write_address, wr_data=uint8_t(write_data >> 32), wr_en=write_enable, valid=1),
                b4.p1_in_t(addr=read_address, valid=read_enable))
        r5 = b5(b5.p0_in_t(addr=write_address, wr_data=uint8_t(write_data >> 40), wr_en=write_enable, valid=1),
                b5.p1_in_t(addr=read_address, valid=read_enable))
        r6 = b6(b6.p0_in_t(addr=write_address, wr_data=uint8_t(write_data >> 48), wr_en=write_enable, valid=1),
                b6.p1_in_t(addr=read_address, valid=read_enable))
        r7 = b7(b7.p0_in_t(addr=write_address, wr_data=uint8_t(write_data >> 56), wr_en=write_enable, valid=1),
                b7.p1_in_t(addr=read_address, valid=read_enable))
        r8 = b8(b8.p0_in_t(addr=write_address, wr_data=uint8_t(write_data >> 64), wr_en=write_enable, valid=1),
                b8.p1_in_t(addr=read_address, valid=read_enable))
        data: uint72_t = (uint72_t(r0.p1.rd_data) << 0) | (uint72_t(r1.p1.rd_data) << 8) | (uint72_t(r2.p1.rd_data) << 16) | (uint72_t(r3.p1.rd_data) << 24) | (uint72_t(r4.p1.rd_data) << 32) | (uint72_t(r5.p1.rd_data) << 40) | (uint72_t(r6.p1.rd_data) << 48) | (uint72_t(r7.p1.rd_data) << 56) | (uint72_t(r8.p1.rd_data) << 64)
        return words72_t(valid=r0.p1.valid, data=data)
    return memory
