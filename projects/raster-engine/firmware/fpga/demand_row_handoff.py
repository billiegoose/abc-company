# pyright: reportInvalidTypeForm=none
"""A request/completion handshake for the two packet-row banks."""
from pypeline import *
from hardware.font_v2.types import font_v2_config_t, packed_font_config_t
from fpga.demand_producer import make_demand_producer
from fpga.demand_x import x_pixels_t
from fpga.demand_y import y_upload_t
from fpga.pingpong import schedule_timing_t


@struct
class row_request_t(NamedTuple):
    row: uint11_t
    token: uint1_t


@struct
class row_writer_t(NamedTuple):
    token: uint1_t
    success: uint1_t
    address: uint12_t
    packet: uint24_t
    write: uint1_t
    text_address: uint12_t
    font_address_a: uint10_t
    font_address_b: uint10_t
    invalid: uint1_t
    font_enable: uint1_t = 0
    fault_code: uint16_t = 0


@struct
class row_scan_t(NamedTuple):
    request: row_request_t
    rendering: uint1_t
    deadline: uint1_t


def make_row_writer(image=None, shared_memory=True, *, packed=False, producer=None):
    if producer is None:
        producer = make_demand_producer(image, shared_memory, packed=packed)
    config_t = packed_font_config_t if packed else font_v2_config_t
    word_t = uint36_t if packed else uint32_t

    @hw_func
    def writer(request_row: uint11_t, request_token: uint1_t, enabled: uint1_t,
               edge_count: uint10_t, config: config_t,
               text_data: uint24_t, font_a: word_t, font_b: word_t) -> row_writer_t:
        phase: Reg[uint2_t] = 0
        row: Reg[uint11_t] = 0
        index: Reg[uint11_t] = 0
        token: Reg[uint1_t] = 0
        completed: Reg[uint1_t] = 0
        result: Reg[uint1_t] = 0
        invalid: Reg[uint1_t] = 0
        queued_pixels: Reg[x_pixels_t]
        first_code: Reg[uint16_t] = 0
        old_code: uint16_t = first_code
        state: uint2_t = phase
        old_row: uint11_t = row
        old_index: uint11_t = index
        old_token: uint1_t = token
        old_completed: uint1_t = completed
        old_result: uint1_t = result
        old_invalid: uint1_t = invalid
        saved: x_pixels_t = queued_pixels
        upload: y_upload_t = y_upload_t(enable=0, kind=0, index=0, data=0)
        active: uint1_t = enabled & ((state == 1) | (state == 2))
        pixels = producer(old_row, edge_count, upload, config, active,
            text_data, font_a, font_b, state == 1, ~active, uint1_t(1))
        queued_pixels = pixels
        address: uint12_t = (uint12_t(old_row[0]) << 11) | uint12_t(old_index)
        # Encode 1..8 pixels as 0..7 and use the freed bit to end the row.
        # Scanout can stop its prefetch without adding and comparing a running
        # pixel total at 148.5 MHz.
        count_minus_one: uint3_t = uint3_t(saved.count - 1)
        last: uint1_t = saved.x + uint12_t(saved.count) == 1920
        packet: uint24_t = (uint24_t(saved.bits) | (uint24_t(saved.layer) << 8)
            | (uint24_t(saved.background) << 14) | (uint24_t(count_minus_one) << 20)
            | (uint24_t(last) << 23))
        write: uint1_t = enabled & (state == 2) & saved.valid & (~saved.error)
        if old_code == 0:
            if pixels.fault_kind != 0:
                first_code = (uint16_t(pixels.fault_kind) << 12) | uint16_t(old_row)
            elif write & (old_index == 2047):
                first_code = uint16_t(0x6000) | uint16_t(old_row)
            elif enabled & (state == 2) & saved.error:
                first_code = uint16_t(0x6000) | uint16_t(old_row)
        if not enabled:
            # A declined or interrupted request completes unsuccessfully so
            # neither side waits for a request across an asset reload.
            phase = 0
            if request_token != old_completed:
                completed = request_token
                result = 0
        elif state == 0:
            if request_token != old_completed:
                row = request_row
                token = request_token
                index = 0
                invalid = 0
                phase = 1
        elif state == 1:
            phase = 2
        elif state == 2:
            if saved.error | (write & (old_index == 2047)):
                invalid = 1
                result = 0
                phase = 3
            elif saved.done:
                result = 1
                phase = 3
            if write:
                index = old_index + 1
        else:
            # The last packet write precedes the completed token. The result
            # remains stable from before this edge until the next completion.
            completed = old_token
            phase = 0
        return row_writer_t(token=old_completed, success=old_result,
            address=address, packet=packet, write=write,
            text_address=pixels.text_address, font_address_a=pixels.font_address_a,
            font_address_b=pixels.font_address_b, invalid=old_invalid,
            font_enable=pixels.font_enable, fault_code=old_code)
    return writer


@hw_func
def schedule_row(timing: schedule_timing_t, safe_blank: uint1_t, enabled: uint1_t,
                 completed: uint1_t, success: uint1_t) -> row_scan_t:
    request: Reg[row_request_t]
    prefill: Reg[uint1_t] = 1
    armed: Reg[uint1_t] = 0
    rendering: Reg[uint1_t] = 0
    failed: Reg[uint1_t] = 0
    deadline: Reg[uint1_t] = 0
    previous: row_request_t = request
    available: uint1_t = (previous.token == completed) & success
    if not enabled:
        rendering = 0
        armed = 0
        prefill = 1
        failed = 0
        deadline = 0
    elif timing.bootstrap:
        rendering = 0
        armed = 0
        prefill = 1
        failed = 0
    elif safe_blank & prefill & (previous.token == completed):
        request = row_request_t(row=0, token=~previous.token)
        prefill = 0
        armed = 1
    elif timing.handoff:
        if timing.end_frame:
            rendering = 0
        if timing.claim & (~failed):
            if armed & available & (previous.row == timing.wanted):
                rendering = 1
                if timing.start_next:
                    request = row_request_t(row=timing.following, token=~previous.token)
            else:
                rendering = 0
                deadline = 1
                failed = 1
    # Requests are bundled. The sender holds row through the round trip;
    # the receiver synchronizes token before looking at row.
    return row_scan_t(request=previous, rendering=rendering, deadline=deadline)
