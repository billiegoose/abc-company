# pyright: reportInvalidTypeForm=none
"""Storage-only replica of the private journal's three RAM interfaces.

Keep widths, depths, separate write enables, common classification write
address, shared read address and one-cycle read latency identical to journal.
The actual RAM instances with mount/query ownership are in journal_boundary.
"""
from pypeline import *
from ram import make_ram
from anana_i.journal_record import uint512_t

PART('xc7a35tcpg236-1')
reset: Input[uint1_t]
write_raw: Input[uint1_t]
write_addr: Input[uint10_t]
write_data: Input[uint512_t]
write_direct: Input[uint1_t]
write_hidden: Input[uint1_t]
flag_addr: Input[uint10_t]
flag_value: Input[uint1_t]
rd_index: Input[uint10_t]
rd: Input[uint1_t]
row: Output[uint512_t]
row_addr: Output[uint10_t]
row_valid: Output[uint1_t]
direct_bit: Output[uint1_t]
hidden_bit: Output[uint1_t]

raw, _ = make_ram(uint512_t, 1024, ports=('w', 'r'), read_latency=1)
direct, _ = make_ram(uint1_t, 1024, ports=('w', 'r'), read_latency=1)
hidden, _ = make_ram(uint1_t, 1024, ports=('w', 'r'), read_latency=1)


@MAIN(100.0)
def boundary():
    a = raw(raw.p0_in_t(addr=write_addr, wr_data=write_data, wr_en=write_raw & (~reset), valid=1), raw.p1_in_t(addr=rd_index, valid=rd & (~reset)))
    d = direct(direct.p0_in_t(addr=flag_addr, wr_data=flag_value, wr_en=write_direct & (~reset), valid=1), direct.p1_in_t(addr=rd_index, valid=rd & (~reset)))
    f = hidden(hidden.p0_in_t(addr=flag_addr, wr_data=flag_value, wr_en=write_hidden & (~reset), valid=1), hidden.p1_in_t(addr=rd_index, valid=rd & (~reset)))
    row = a.p1.rd_data
    row_addr = a.p1.addr
    row_valid = a.p1.valid
    direct_bit = d.p1.rd_data
    hidden_bit = f.p1.rd_data
