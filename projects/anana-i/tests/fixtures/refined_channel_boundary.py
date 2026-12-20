# pyright: reportInvalidTypeForm=none
"""Same full-width #119 virtual boundary, with the refined storage factories."""
from pypeline import *
from anana_i.channels import (request_t, response_t, payload_t, event_t,
                              framed_stream_t)
from anana_i.channel_storage import make_elastic_buffer, make_framed_stream
PART('xc7a35tcpg236-1')
request: Input[request_t]
control_request: Input[request_t]
response: Input[response_t]
payload: Input[payload_t]
event: Input[event_t]
valids: Input[uint5_t]
readies: Input[uint5_t]
cancel: Input[uint1_t]
fenced_reset: Input[uint1_t]
start_valid: Input[uint1_t]
transaction: Input[uint8_t]
length: Input[uint13_t]
byte_valid: Input[uint1_t]
byte_data: Input[uint8_t]
done_ready: Input[uint1_t]
requests = make_elastic_buffer(request_t)
responses = make_elastic_buffer(response_t)
payloads = make_elastic_buffer(payload_t)
events = make_elastic_buffer(event_t)
controls = make_elastic_buffer(request_t)
framer = make_framed_stream()
rq: Output[request_t]
rs: Output[response_t]
pb: Output[payload_t]
ev: Output[event_t]
ct: Output[request_t]
input_ready: Output[uint5_t]
output_valid: Output[uint5_t]
idle: Output[uint5_t]
framed: Output[framed_stream_t]


@MAIN(100.0)
def boundary():
    a = requests(request, uint1_t(valids >> 0), uint1_t(readies >> 0), cancel, fenced_reset)
    b = responses(response, uint1_t(valids >> 1), uint1_t(readies >> 1), uint1_t(0), fenced_reset)
    c = payloads(payload, uint1_t(valids >> 2), uint1_t(readies >> 2), uint1_t(0), fenced_reset)
    d = events(event, uint1_t(valids >> 3), uint1_t(readies >> 3), uint1_t(0), fenced_reset)
    # Cancellation has independently reserved storage and cannot be blocked by
    # a full/stalled ordinary channel. This is a transport fixture, not dispatch.
    e = controls(control_request, uint1_t(valids >> 4), uint1_t(readies >> 4), uint1_t(0), fenced_reset)
    rq = a.data
    rs = b.data
    pb = c.data
    ev = d.data
    ct = e.data
    input_ready = concat(e.input_ready, d.input_ready, c.input_ready, b.input_ready, a.input_ready)
    output_valid = concat(e.output_valid, d.output_valid, c.output_valid, b.output_valid, a.output_valid)
    idle = concat(e.idle, d.idle, c.idle, b.idle, a.idle)
    framed = framer(start_valid, transaction, length, byte_valid, byte_data,
                    uint1_t(readies >> 0), done_ready, cancel, fenced_reset)
