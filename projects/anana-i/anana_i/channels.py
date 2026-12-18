# pyright: reportInvalidTypeForm=none
"""Single-clock ABI v2 transport. Service validation/authority live above this layer.

Every return describes signals BEFORE the current rising edge. A synchronous
fenced_reset suppresses handshakes and clears occupancy on that edge; only the
trusted fabric may assert it after isolating both ends. cancel blocks admission,
never retracts an offered item or discards buffered data. Hold it through drain.
"""
from pypeline import *

uint40_t = make_uint_t(40)
uint112_t = make_uint_t(112)
uint128_t = make_uint_t(128)
uint256_t = make_uint_t(256)


@struct
class request_t(NamedTuple):
    version: uint8_t
    transaction: uint8_t
    opcode: uint8_t
    selector: uint8_t
    destination: uint64_t
    endpoint_incarnation: uint32_t
    domain: uint64_t
    name_length: uint8_t
    name: uint256_t
    object: uint128_t
    offset: uint32_t
    length: uint16_t
    subject_application: uint32_t
    subject_incarnation: uint32_t
    rights: uint16_t
    conditions: uint8_t
    lifetime: uint8_t
    session: uint32_t
    control: uint8_t
    reserved: uint256_t


@struct
class response_t(NamedTuple):
    version: uint8_t
    transaction: uint8_t
    status: uint8_t
    reserved: uint8_t
    domain: uint64_t
    length: uint16_t
    epoch: uint32_t
    reserved_tail: uint112_t


@struct
class payload_t(NamedTuple):
    transaction: uint8_t
    data: uint8_t
    last: uint8_t


@struct
class event_t(NamedTuple):
    version: uint8_t
    kind: uint8_t
    domain: uint64_t
    epoch: uint32_t
    sequence: uint32_t
    name_length: uint8_t
    name: uint256_t
    object: uint128_t
    reserved: uint40_t


def make_elastic_buffer(data_t):
    """Exactly two entries, one-cycle minimum latency, no fall-through.

    ready depends only on registered occupancy and admission controls, never
    downstream ready. valid/data depend only on registered state (reset masks
    valid after fencing). At occupancy one, push+pop sustains one item/cycle.
    Full buffers recover ready on the cycle after a pop. Invalid data is zero.
    A CANCEL request needs its OWN buffer, independent of ordinary requests.
    """
    @struct
    class elastic_t(NamedTuple):
        input_ready: uint1_t
        output_valid: uint1_t
        data: data_t
        idle: uint1_t

    @hw_func
    def elastic(data: data_t, valid: uint1_t, ready: uint1_t,
                cancel: uint1_t, fenced_reset: uint1_t) -> elastic_t:
        front: Reg[data_t]
        back: Reg[data_t]
        count: Reg[uint2_t] = 0
        n: uint2_t = count
        input_ready: uint1_t = (n < 2) & (~cancel) & (~fenced_reset)
        output_valid: uint1_t = (n != 0) & (~fenced_reset)
        output_data: data_t
        if output_valid:
            output_data = front
        push: uint1_t = input_ready & valid
        pop: uint1_t = output_valid & ready
        if fenced_reset:
            count = 0
            # Clear private storage as well as validity on a fenced domain reset.
            front = output_data
            back = output_data
        else:
            if pop & (n == 2):
                front = back
            if push:
                if (n == 0) | ((n == 1) & pop):
                    front = data
                else:
                    back = data
            if push & (~pop):
                count = n + 1
            elif pop & (~push):
                count = n - 1
        return elastic_t(input_ready=input_ready, output_valid=output_valid,
                         data=output_data, idle=(n == 0) & (~fenced_reset))

    return elastic


@struct
class framed_stream_t(NamedTuple):
    start_ready: uint1_t
    byte_ready: uint1_t
    valid: uint1_t
    payload: payload_t
    done_valid: uint1_t
    transaction: uint8_t


def make_framed_stream():
    """Committed result -> noninterleaved bytes -> held completion notification.

    start reserves a caller-owned immutable result of length 0..8191. The caller
    has already authorized disclosure and reserved staging. cancel stops new
    starts; committed results finish unchanged, including on the cancel edge.
    Raw bytes obey ready/valid. done transfers only AFTER the final payload beat;
    the caller may then offer its terminal response. Empty results emit no beat.
    No next start until done is consumed. Error/precommit cancellation terminals
    belong to the transaction controller, not this committed-success framer.
    """
    queue = make_elastic_buffer(payload_t)

    @hw_func
    def stream(start_valid: uint1_t, transaction: uint8_t, length: uint13_t,
               byte_valid: uint1_t, data: uint8_t, ready: uint1_t,
               done_ready: uint1_t, cancel: uint1_t,
               fenced_reset: uint1_t) -> framed_stream_t:
        active: Reg[uint1_t] = 0
        remaining: Reg[uint13_t] = 0
        saved_transaction: Reg[uint8_t] = 0
        done: Reg[uint1_t] = 0
        was_active: uint1_t = active
        was_done: uint1_t = done
        left: uint13_t = remaining
        tag: uint8_t = saved_transaction
        start_ready: uint1_t = (~was_active) & (~was_done) & (~cancel) & (~fenced_reset)
        producing: uint1_t = was_active & (left != 0)
        beat = payload_t(transaction=tag, data=data, last=uint8_t(left == 1))
        buffered = queue(beat, byte_valid & producing, ready, uint1_t(0), fenced_reset)
        byte_ready: uint1_t = producing & buffered.input_ready
        done_valid: uint1_t = was_done & (~fenced_reset)
        if fenced_reset:
            active = 0
            remaining = 0
            saved_transaction = 0
            done = 0
        else:
            if start_valid & start_ready:
                saved_transaction = transaction
                remaining = length
                if length == 0:
                    done = 1
                else:
                    active = 1
            if byte_valid & byte_ready:
                remaining = left - 1
            if buffered.output_valid & ready & (buffered.data.last != 0):
                active = 0
                done = 1
            if done_valid & done_ready:
                done = 0
        return framed_stream_t(start_ready=start_ready, byte_ready=byte_ready,
                               valid=buffered.output_valid, payload=buffered.data,
                               done_valid=done_valid, transaction=tag)

    return stream
