# pyright: reportInvalidTypeForm=none
"""Actual mount/query/index controller, external registered compressor return."""
from pypeline import *
from anana_i.journal import make_journal_control, query_t, control_t, compression_t, uint512_t
PART('xc7a35tcpg236-1')
reset: Input[uint1_t]
mount: Input[uint1_t]
query_valid: Input[uint1_t]
query: Input[query_t]
cancel: Input[uint1_t]
flash_ready: Input[uint1_t]
block_valid: Input[uint1_t]
block_error: Input[uint1_t]
block_data: Input[uint512_t]
row_ready: Input[uint1_t]
done_ready: Input[uint1_t]
compressed: Input[compression_t]
result: Output[control_t]
control = make_journal_control()


@MAIN(100.0)
def boundary():
    result = control(reset, mount, query_valid, query, cancel, flash_ready, block_valid,
                     block_error, block_data, row_ready, done_ready, compressed)
