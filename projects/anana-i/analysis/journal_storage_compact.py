# pyright: reportInvalidTypeForm=none
"""Virtual cut of the production compact index with its actual read tag."""
from pypeline import *
from anana_i.journal_storage import make_index, index_read_t, uint512_t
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
result: Output[index_read_t]
index = make_index()


@MAIN(100.0)
def boundary():
    result = index(reset, write_raw, write_addr, write_data, write_direct,
                   write_hidden, flag_addr, flag_value, rd, rd_index)
