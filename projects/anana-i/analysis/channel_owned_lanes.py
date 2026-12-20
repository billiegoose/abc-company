# pyright: reportInvalidTypeForm=none
"""Four real service framer instances; headers/results remain with their owners."""
from pypeline import *
from anana_i.channels import framed_stream_t
from anana_i.channel_storage import make_framed_stream
PART('xc7a35tcpg236-1')
framer = make_framed_stream()

@struct
class frame_input_t(NamedTuple):
    start_valid: uint1_t
    transaction: uint8_t
    length: uint13_t
    byte_valid: uint1_t
    data: uint8_t
    ready: uint1_t
    done_ready: uint1_t
    cancel: uint1_t

inputs: Input[frame_input_t[4]]
fenced_reset: Input[uint1_t]
outputs: Output[framed_stream_t[4]]

@MAIN(100.0)
def boundary():
    out: framed_stream_t[4]
    for i in range(4):
        x = inputs[i]
        out[i] = framer(x.start_valid, x.transaction, x.length,
                        x.byte_valid, x.data, x.ready, x.done_ready,
                        x.cancel, fenced_reset)
    outputs = out
