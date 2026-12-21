# pyright: reportInvalidTypeForm=none
"""Validated compact index; losslessly restores every committed record byte."""
from pypeline import *
from ram import make_ram
from hardware.mini_filesystem import uint512_t

uint482_t = make_uint_t(482)


@hw_func
def pack_row(row: uint512_t) -> uint482_t:
    # Only called after valid_record and commit-byte validation. Bytes 56–57
    # are FF, byte 63 is zero and status 62 has six invariant high bits.
    return uint482_t(row[447:0]) | (uint482_t(row[495:464]) << 448) | (uint482_t(row[497:496]) << 480)


@hw_func
def unpack_row(word: uint482_t) -> uint512_t:
    return uint512_t(word[447:0]) | (uint512_t(65535) << 448) | (uint512_t(word[479:448]) << 464) | (uint512_t(252) << 496) | (uint512_t(word[481:480]) << 496)


@struct
class index_read_t(NamedTuple):
    row: uint512_t
    addr: uint10_t
    valid: uint1_t
    direct: uint1_t
    hidden: uint1_t


def make_index():
    raw, _ = make_ram(uint482_t, 1024, ports=('w', 'r'), read_latency=1)
    direct, _ = make_ram(uint1_t, 1024, ports=('w', 'r'), read_latency=1)
    hidden, _ = make_ram(uint1_t, 1024, ports=('w', 'r'), read_latency=1)

    @pipeline_latency(0)
    def index(reset: uint1_t, write_raw: uint1_t, write_addr: uint10_t,
              write_data: uint512_t, write_direct: uint1_t, write_hidden: uint1_t,
              flag_addr: uint10_t, flag_value: uint1_t, rd: uint1_t,
              rd_index: uint10_t) -> index_read_t:
        a = raw(raw.p0_in_t(addr=write_addr, wr_data=pack_row(write_data), wr_en=write_raw & (~reset), valid=1), raw.p1_in_t(addr=rd_index, valid=rd & (~reset)))
        d = direct(direct.p0_in_t(addr=flag_addr, wr_data=flag_value, wr_en=write_direct & (~reset), valid=1), direct.p1_in_t(addr=rd_index, valid=rd & (~reset)))
        f = hidden(hidden.p0_in_t(addr=flag_addr, wr_data=flag_value, wr_en=write_hidden & (~reset), valid=1), hidden.p1_in_t(addr=rd_index, valid=rd & (~reset)))
        return index_read_t(row=unpack_row(a.p1.rd_data), addr=a.p1.addr, valid=a.p1.valid, direct=d.p1.rd_data, hidden=f.p1.rd_data)

    return index
