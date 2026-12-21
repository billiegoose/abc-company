# pyright: reportInvalidTypeForm=none
"""Virtual-I/O characterization of the actual BLAKE2s compression datapath."""
from pypeline import *
from anana_i.blake2s import initialize, compress_step, fold, uint256_t, uint512_t

PART('xc7a35tcpg236-1')
state: Input[uint512_t]
message_block: Input[uint512_t]
round_index: Input[uint4_t]
step_index: Input[uint3_t]
chaining: Input[uint256_t]
byte_count: Input[uint32_t]
final_block: Input[uint1_t]
next_state: Output[uint512_t]
initial_state: Output[uint512_t]
folded: Output[uint256_t]


@MAIN(100.0)
def boundary():
    initial_state = initialize(chaining, byte_count, final_block)
    v = compress_step(state, message_block, round_index, step_index)
    next_state = v
    folded = fold(chaining, v)
