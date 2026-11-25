# pyright: reportInvalidTypeForm=none
"""One RFV2 single-line renderer, with registered requests and glyph buffering.

Width clips an unwrapped line. Newline/control characters are ignored. Row N
selects one glyph row directly; rows >=32 are blank. The caller owns one-clock
text/font RAM and keeps request fields stable until done. Bit zero is leftmost.
"""
from pypeline import *
from hardware.font_v2.renderer import read_glyph_row
from hardware.font_v2.types import font_v2_config_t, glyph_row_t


@struct
class text_pixels_t(NamedTuple):
    text_address: uint12_t
    font_address_a: uint10_t
    font_address_b: uint10_t
    valid: uint1_t
    bits: uint8_t
    count: uint4_t
    x: uint11_t
    busy: uint1_t
    done: uint1_t
    error: uint1_t


@hw_func
def text_pixels(config: font_v2_config_t, ready: uint1_t,
                text_data: uint24_t, font_a: uint32_t, font_b: uint32_t,
                row_y: uint6_t, text_start: uint12_t, text_end: uint12_t,
                width: uint11_t, start: uint1_t, stop: uint1_t,
                take: uint1_t) -> text_pixels_t:
    request_start: Reg[uint1_t] = 0
    request_stop: Reg[uint1_t] = 1
    request_ready: Reg[uint1_t] = 0
    request_config: Reg[font_v2_config_t]
    request_row: Reg[uint6_t] = 0
    request_first: Reg[uint12_t] = 0
    request_end: Reg[uint12_t] = 0
    request_width: Reg[uint11_t] = 0
    local_start: uint1_t = request_start
    local_stop: uint1_t = request_stop
    local_ready: uint1_t = request_ready
    local_config: font_v2_config_t = request_config
    local_row: uint6_t = request_row
    local_first: uint12_t = request_first
    local_end: uint12_t = request_end
    local_width: uint11_t = request_width
    state: Reg[uint3_t] = 0  # idle, glyph mailbox, drain, merge
    window: Reg[uint64_t] = 0
    frontier: Reg[uint11_t] = 0
    goal: Reg[uint11_t] = 0
    ending: Reg[uint1_t] = 0
    incoming: Reg[uint21_t] = 0
    halt_reader: Reg[uint1_t] = 0
    fault: Reg[uint1_t] = 0
    queued: Reg[glyph_row_t]
    queued_valid: Reg[uint1_t] = 0
    old_queued: glyph_row_t = queued
    old_queued_valid: uint1_t = queued_valid
    phase: uint3_t = state
    old_frontier: uint11_t = frontier
    old_window: uint64_t = window
    old_goal: uint11_t = goal
    old_ending: uint1_t = ending
    old_fault: uint1_t = fault
    old_halt: uint1_t = halt_reader
    halt_reader = 0
    active: uint1_t = ready & local_ready & (~start) & (~stop) & (~local_start) & (~local_stop)
    remaining: uint11_t = old_goal - old_frontier
    count: uint4_t = 8
    if remaining < 8:
        count = uint4_t(remaining)
    offer: uint1_t = (phase == 2) & (old_frontier < old_goal) & active
    done: uint1_t = (phase == 2) & old_ending & (old_frontier == old_goal) & active
    # Child readiness depends only on the registered glyph slot. In particular,
    # cancellation cannot ripple through ready into font-RAM address selection.
    reader_take: uint1_t = ~old_queued_valid
    blank_start: uint1_t = local_start & (local_row >= 32)
    # Classify LF with the other controls once the reader captures the codepoint.
    glyph = read_glyph_row(local_config, local_ready, text_data, font_a, font_b,
        local_row, local_end, local_first, int13_t(0),
        local_start & (local_row < 32), local_stop | old_halt | blank_start, reader_take, 1, 1)
    if glyph.valid & reader_take & (phase != 0):
        queued = glyph.row
        queued_valid = 1
    if local_start & local_ready:
        state = 1
        frontier = 0
        goal = 0
        window = 0
        ending = 0
        queued_valid = 0
        fault = local_width == 0
        if (local_width == 0) | (local_row >= 32):
            ending = 1
            goal = local_width
            state = 2
    elif local_stop | (~local_ready):
        # Retire validity only; payload is overwritten on the next start.
        state = 0
        queued_valid = 0
    elif phase == 1:
        if old_queued_valid:
            mail: glyph_row_t = old_queued
            queued_valid = 0
            if (mail.kind != 0) | (mail.origin >= int13_t(local_width)):
                ending = 1
                goal = local_width
                state = 2
                halt_reader = 1
            else:
                masked: uint21_t = 0
                for column in range(21):
                    masked = masked | (uint21_t(mail.bits[column] & (column < mail.width)) << column)
                incoming = masked
                goal = uint11_t(mail.origin)
                if mail.origin < int13_t(old_frontier):
                    fault = 1
                    goal = old_frontier
                state = 2
    elif phase == 2:
        if offer & take:
            window = old_window >> uint6_t(count)
            frontier = old_frontier + uint11_t(count)
        elif old_frontier == old_goal:
            state = 3
            if old_ending:
                state = 0
    elif phase == 3:
        window = old_window | uint64_t(incoming)
        state = 1
    if old_halt:
        queued_valid = 0
    request_start = start & ready
    request_stop = stop | (~ready)
    request_ready = ready
    # Ownership holds the published configuration stable during rendering.
    # Keep its wide register bank off the per-command start enable.
    request_config = config
    if start & ready:
        request_row = row_y
        request_first = text_start
        request_end = text_end
        request_width = width
    return text_pixels_t(text_address=glyph.text_address,
        font_address_a=glyph.font_address_a, font_address_b=glyph.font_address_b,
        valid=offer, bits=uint8_t(old_window), count=count, x=old_frontier,
        busy=(phase != 0) & ready & local_ready, done=done, error=old_fault & active)
