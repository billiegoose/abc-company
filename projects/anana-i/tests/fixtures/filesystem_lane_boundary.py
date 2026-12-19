# pyright: reportInvalidTypeForm=none
from pypeline import *
from anana_i.filesystem import block_request_t
from anana_i.filesystem_qspi import private_qspi, lane_t
PART('xc7a35tcpg236-1')
dq: Input[uint4_t]
request: Input[block_request_t]
reset: Input[uint1_t]
result: Output[lane_t]

@MAIN(100.0)
def boundary():
    result = private_qspi(dq,request,reset)
