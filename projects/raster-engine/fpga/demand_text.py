# pyright: reportInvalidTypeForm=none
"""One RFV2 text-row engine producing backpressured groups of up to 8 pixels.

Caller owns synchronous text/font RAM. Text contains Unicode codepoints, not
positioned glyphs. All request/configuration inputs remain stable until done.
Output bit zero is the leftmost pixel. Width is the TEXT node's wrap width.
This is the X interpreter's text execution unit, not a per-layer instance.
"""
from pypeline import *
from hardware.font_v2.renderer import read_glyph_row
from hardware.font_v2.types import font_v2_config_t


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
    next_index: uint12_t
    error: uint1_t


@hw_func
def text_pixels(config: font_v2_config_t, ready: uint1_t,
                text_data: uint24_t, font_a: uint32_t, font_b: uint32_t,
                row_y: uint6_t, text_start: uint12_t, text_end: uint12_t,
                width: uint11_t, start: uint1_t, stop: uint1_t,
                take: uint1_t, discard: uint1_t = 0) -> text_pixels_t:
    state: Reg[uint3_t] = 0  # idle, glyph mailbox, drain, merge
    window: Reg[uint64_t] = 0
    frontier: Reg[uint11_t] = 0
    goal: Reg[uint11_t] = 0
    ending: Reg[uint1_t] = 0
    final_glyph: Reg[uint1_t] = 0
    incoming: Reg[uint21_t] = 0
    next_index: Reg[uint12_t] = 0
    halt_reader: Reg[uint1_t] = 0
    fault: Reg[uint1_t] = 0
    phase: uint3_t = state
    old_frontier: uint11_t = frontier
    old_window: uint64_t = window
    remaining: uint11_t = goal - old_frontier
    count: uint4_t = 8
    if remaining < 8:
        count = uint4_t(remaining)
    offer: uint1_t = (phase == 2) & (old_frontier < goal) & ready & (~start) & (~stop) & (~discard)
    done: uint1_t = (phase == 2) & ending & (old_frontier == goal) & ready & (~start) & (~stop)
    old_next: uint12_t = next_index
    old_fault: uint1_t = fault
    old_halt: uint1_t = halt_reader
    halt_reader = 0
    glyph = read_glyph_row(config, ready, text_data, font_a, font_b,
        row_y, text_end, text_start, int13_t(0), start,
        stop | old_halt, (phase == 1) & (~start) & (~stop))
    if start & ready:
        state = 1
        frontier = 0
        goal = 0
        window = 0
        ending = 0
        final_glyph = 0
        next_index = text_start
        fault = width == 0
        if width == 0:
            ending = 1
            state = 2
    elif stop | (~ready):
        state = 0
        window = 0
    elif phase == 1:
        if glyph.valid:
            mail = glyph.row
            beyond: uint1_t = (mail.origin + int13_t(mail.width)) > int13_t(width)
            oversized_first: uint1_t = beyond & (mail.index == text_start) & (mail.origin == 0)
            if (mail.kind != 0) | (beyond & (~oversized_first)):
                ending = 1
                next_index = mail.after
                if mail.kind == 0:
                    next_index = mail.index
                goal = width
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
                final_glyph = oversized_first
                if oversized_first:
                    next_index = mail.after
                    halt_reader = 1
                state = 2
    elif phase == 2:
        if discard & (old_frontier < goal):
            # Line seeking needs wrapping/continuation, not a stream of blanks.
            frontier = goal
            window = 0
        elif offer & take:
            window = old_window >> uint6_t(count)
            frontier = old_frontier + uint11_t(count)
        elif old_frontier == goal:
            state = 3
            if ending:
                state = 0
    elif phase == 3:
        window = old_window | uint64_t(incoming)
        state = 1
        if final_glyph:
            ending = 1
            goal = width
            state = 2
    return text_pixels_t(text_address=glyph.text_address,
        font_address_a=glyph.font_address_a, font_address_b=glyph.font_address_b,
        valid=offer, bits=uint8_t(old_window), count=count, x=old_frontier,
        busy=(phase != 0) & ready, done=done, next_index=old_next, error=old_fault)
