# pyright: reportInvalidTypeForm=none
"""Refined ABI v2 elastic storage; use these factories at new channel boundaries.

Types and the independent #119 baseline remain in channels.py. The router's
existing transaction/offer registers are owners, not additional FIFO stages.
"""
from pypeline import *
from anana_i.channels import framed_stream_t, payload_t


def make_elastic_buffer(data_t):
    """Two banks; move ownership, never copy a live wide word between banks.

    Head and tail alternate on pop and push respectively. When equal, full
    distinguishes two entries from empty. The reset clears both physical
    banks as well as ownership; all invalid data outputs are zero.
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
        bank0: Reg[data_t]
        bank1: Reg[data_t]
        head: Reg[uint1_t] = 0
        tail: Reg[uint1_t] = 0
        full: Reg[uint1_t] = 0
        empty: uint1_t = (head == tail) & (~full)
        input_ready: uint1_t = (~full) & (~cancel) & (~fenced_reset)
        output_valid: uint1_t = (~empty) & (~fenced_reset)
        output_data: data_t
        if output_valid:
            if head:
                output_data = bank1
            else:
                output_data = bank0
        push: uint1_t = input_ready & valid
        pop: uint1_t = output_valid & ready
        # One common input-data mask. Each bank has a local write-enable;
        # only the input, never another bank's data, feeds its register.
        write_data: data_t
        if ~fenced_reset:
            write_data = data
        if fenced_reset | (push & (~tail)):
            bank0 = write_data
        if fenced_reset | (push & tail):
            bank1 = write_data
        if fenced_reset:
            head = 0
            tail = 0
            full = 0
        else:
            if pop:
                head = ~head
                full = 0
            if push:
                tail = ~tail
                if (~pop) & (~empty):
                    full = 1
        return elastic_t(input_ready=input_ready, output_valid=output_valid,
                         data=output_data, idle=empty & (~fenced_reset))

    return elastic


@struct
class byte_beat_t(NamedTuple):
    data: uint8_t
    last: uint1_t


def make_framed_stream():
    """One immutable transaction tag; only byte + final bit per queue entry."""
    queue = make_elastic_buffer(byte_beat_t)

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
        beat = byte_beat_t(data=data, last=uint1_t(left == 1))
        buffered = queue(beat, byte_valid & producing, ready, uint1_t(0), fenced_reset)
        byte_ready: uint1_t = producing & buffered.input_ready
        done_valid: uint1_t = was_done & (~fenced_reset)
        payload: payload_t
        if buffered.output_valid:
            payload = payload_t(transaction=tag, data=buffered.data.data,
                                last=uint8_t(buffered.data.last))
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
            if buffered.output_valid & ready & buffered.data.last:
                active = 0
                done = 1
            if done_valid & done_ready:
                done = 0
        return framed_stream_t(start_ready=start_ready, byte_ready=byte_ready,
                               valid=buffered.output_valid, payload=payload,
                               done_valid=done_valid, transaction=tag)

    return stream
