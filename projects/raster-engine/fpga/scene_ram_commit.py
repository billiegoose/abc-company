# pyright: reportInvalidTypeForm=none
"""Validate an immutable RAM scene, then replace raster assets under a lease.

The producer retains ownership until submission. After submission it must
not mutate the RAM until done. The consumer has no filesystem dependency.
Reads are ordered, synchronous and pipelined; every returned address is
checked. No destination write is permitted during validation.
"""
from pypeline import *
from fpga.demand_loader import consume_scene_byte, demand_load_t
from fpga.rounded_format import RDC2_CODEPOINTS_OFFSET, RDC2_MAX_LENGTH

# A complete pass normally needs length + a few pipeline clocks. Bound the
# transaction even if a memory response goes missing. This leaves >17,000
# renderer clocks of the nominal 49,500-clock VBI for lease and row startup.
PASS_CLOCK_LIMIT = 30000


@struct
class scene_ram_response_t(NamedTuple):
    valid: uint1_t
    address: uint15_t
    data: uint8_t


@struct
class scene_commit_t(NamedTuple):
    read: uint1_t
    address: uint15_t
    assets: demand_load_t
    busy: uint1_t
    done: uint1_t
    error: uint1_t


@hw_func
def commit_ram_scene(response: scene_ram_response_t, submit: uint1_t,
                     length: uint16_t, retire_window: uint1_t,
                     copy_granted: uint1_t, font_layout: uint32_t) -> scene_commit_t:
    # 0 idle, 1 reset validation, 2 validate, 3 wait retirement window,
    # 4 wait exclusive lease, 5 reset replay, 6 replay, 7 complete.
    phase: Reg[uint3_t] = 0
    size: Reg[uint16_t] = 0
    issued: Reg[uint16_t] = 0
    received: Reg[uint16_t] = 0
    elapsed: Reg[uint16_t] = 0
    active: Reg[demand_load_t]
    available: Reg[uint1_t] = 0
    bad: Reg[uint1_t] = 0
    parsed: Reg[demand_load_t]
    state: uint3_t = phase
    count: uint16_t = size
    sent: uint16_t = issued
    returned: uint16_t = received
    ticks: uint16_t = elapsed
    ready: uint1_t = available
    error: uint1_t = bad
    metadata: demand_load_t = active
    decoded: demand_load_t = parsed
    resetting: uint1_t = (state == 1) | (state == 5)
    reading: uint1_t = (state == 2) | (state == 6)
    copying: uint1_t = state == 6
    read: uint1_t = reading & (sent < count) & (~decoded.error)
    response_bad: uint1_t = reading & response.valid & ((returned >= sent) | (response.address != uint15_t(returned)))
    byte_valid: uint1_t = reading & response.valid & (~response_bad)
    parsed = consume_scene_byte(response.data, byte_valid, response_bad,
                                resetting, count, uint1_t(1), uint1_t(1))
    if state == 0:
        if submit:
            size = length
            bad = 0
            if (length < RDC2_CODEPOINTS_OFFSET) | (length > RDC2_MAX_LENGTH):
                bad = 1
                phase = 7
            else:
                phase = 1
    elif resetting:
        issued = 0
        received = 0
        elapsed = 0
        phase = state+1
    elif reading:
        elapsed = ticks+1
        if read:
            issued = sent+1
        if byte_valid:
            received = returned+1
        if response_bad | decoded.error | (ticks >= PASS_CLOCK_LIMIT):
            bad = 1
            phase = 7
        elif decoded.ready & (returned == count) & (sent == count):
            if copying:
                active = decoded
                available = 1
                phase = 7
            elif (decoded.text_count != 0) & (decoded.font_layout != font_layout):
                bad = 1
                phase = 7
            else:
                phase = 3
    elif state == 3:
        # Never withdraw a healthy scene late in blanking, after the next
        # frame may already have been admitted. Cold boot needs no retirement.
        if (~ready) | retire_window:
            available = 0
            phase = 4
    elif state == 4:
        if copy_granted:
            phase = 5
    elif state == 7:
        phase = 0
    assets = demand_load_t(ready=ready,error=error & (~ready),
        palette_write=copying & decoded.palette_write,edge_write=copying & decoded.edge_write,
        text_write=copying & decoded.text_write,codepoint_write=copying & decoded.codepoint_write,
        curve_write=copying & decoded.curve_write,index=decoded.index,data=decoded.data,
        edge_count=metadata.edge_count,text_count=metadata.text_count,
        codepoint_count=metadata.codepoint_count,font_layout=metadata.font_layout)
    return scene_commit_t(read=read,address=uint15_t(sent),assets=assets,
        busy=state != 0,done=state == 7,error=error)
