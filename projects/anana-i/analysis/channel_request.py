# pyright: reportInvalidTypeForm=none
"""Virtual full-width request buffer; deliberately all bits live."""
from pypeline import *
from anana_i.channels import request_t
from anana_i.channel_storage import make_elastic_buffer
PART('xc7a35tcpg236-1')
queue = make_elastic_buffer(request_t)
data: Input[request_t]
valid: Input[uint1_t]
ready: Input[uint1_t]
cancel: Input[uint1_t]
fenced_reset: Input[uint1_t]
output_data: Output[request_t]
input_ready: Output[uint1_t]
output_valid: Output[uint1_t]
idle: Output[uint1_t]

@MAIN(100.0)
def boundary():
    out = queue(data, valid, ready, cancel, fenced_reset)
    output_data = out.data
    input_ready = out.input_ready
    output_valid = out.output_valid
    idle = out.idle
