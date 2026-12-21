# pyright: reportInvalidTypeForm=none
"""Actual sequential compression boundary, virtual stable message/chaining inputs."""
from pypeline import *
from anana_i.blake2s import make_compressor, compression_t, uint512_t, uint256_t
PART('xc7a35tcpg236-1')
reset: Input[uint1_t]
start: Input[uint1_t]
message_block: Input[uint512_t]
chaining: Input[uint256_t]
byte_count: Input[uint32_t]
final_block: Input[uint1_t]
result: Output[compression_t]
compress = make_compressor()


@MAIN(100.0)
def boundary():
    result = compress(reset, start, message_block, chaining, byte_count, final_block)
