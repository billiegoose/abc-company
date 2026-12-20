# pyright: reportInvalidTypeForm=none
"""Four independent ordinary/control headers, responses and service framers.

One copy per logical direction; virtual IO, not a fabric or board design.
The controller owns attestation, admission, terminal ordering and staging.
"""
from pypeline import *
from anana_i.channels import request_t, response_t, framed_stream_t
from anana_i.channel_storage import make_elastic_buffer, make_framed_stream
PART('xc7a35tcpg236-1')
requests = make_elastic_buffer(request_t)
controls = make_elastic_buffer(request_t)
responses = make_elastic_buffer(response_t)
framer = make_framed_stream()

@struct
class lane_input_t(NamedTuple):
    request: request_t
    control: request_t
    response: response_t
    request_valid: uint1_t
    control_valid: uint1_t
    response_valid: uint1_t
    request_ready: uint1_t
    control_ready: uint1_t
    response_ready: uint1_t
    cancel: uint1_t
    start_valid: uint1_t
    transaction: uint8_t
    length: uint13_t
    byte_valid: uint1_t
    data: uint8_t
    payload_ready: uint1_t
    done_ready: uint1_t

@struct
class lane_output_t(NamedTuple):
    request: request_t
    control: request_t
    response: response_t
    request_ready: uint1_t
    control_ready: uint1_t
    response_ready: uint1_t
    request_valid: uint1_t
    control_valid: uint1_t
    response_valid: uint1_t
    idle: uint3_t
    framed: framed_stream_t

@hw_func
def lane(x: lane_input_t, reset: uint1_t) -> lane_output_t:
    a = requests(x.request, x.request_valid, x.request_ready, x.cancel, reset)
    b = controls(x.control, x.control_valid, x.control_ready, uint1_t(0), reset)
    c = responses(x.response, x.response_valid, x.response_ready, uint1_t(0), reset)
    d = framer(x.start_valid, x.transaction, x.length, x.byte_valid, x.data,
               x.payload_ready, x.done_ready, x.cancel, reset)
    return lane_output_t(request=a.data, control=b.data, response=c.data,
                         request_ready=a.input_ready, control_ready=b.input_ready,
                         response_ready=c.input_ready, request_valid=a.output_valid,
                         control_valid=b.output_valid, response_valid=c.output_valid,
                         idle=concat(c.idle, b.idle, a.idle), framed=d)

inputs: Input[lane_input_t[4]]
fenced_reset: Input[uint1_t]
outputs: Output[lane_output_t[4]]

@MAIN(100.0)
def boundary():
    result: lane_output_t[4]
    for i in range(4):
        result[i] = lane(inputs[i], fenced_reset)
    outputs = result
