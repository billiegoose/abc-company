# pyright: reportInvalidTypeForm=none
"""Mixed X interpreter with one shared RFV2 text execution unit.

Span ownership is supplied by Y, using bounds rather than glyph ink. TEXT
commands retain raw codepoint pointers and the logical text-row coordinates.
Output is a backpressured small pixel group, never a 64-lane pixel reduction.
"""
from pypeline import *
from hardware.font_v2.types import font_v2_config_t
from fpga.demand_text import text_pixels

SOLID = 0
TEXT = 1
END = 2
TEXT_LEAD = 192


@struct
class x_command_t(NamedTuple):
    op: uint2_t
    length: uint11_t
    layer: uint6_t
    background: uint6_t
    text_start: uint12_t
    text_end: uint12_t
    text_width: uint11_t
    skip: uint11_t
    row_y: uint12_t
    paint_x: uint11_t = 0
    issue_x: uint11_t = 0


@struct
class x_pixels_t(NamedTuple):
    command_ready: uint1_t
    text_address: uint12_t
    font_address_a: uint10_t
    font_address_b: uint10_t
    valid: uint1_t
    bits: uint8_t
    count: uint4_t
    layer: uint6_t
    background: uint6_t
    x: uint12_t
    done: uint1_t
    error: uint1_t
    font_enable: uint1_t = 0
    fault_kind: uint4_t = 0


@hw_func
def execute_x(command: x_command_t, command_valid: uint1_t,
              config: font_v2_config_t, ready: uint1_t,
              text_data: uint24_t, font_a: uint32_t, font_b: uint32_t,
              row_width: uint11_t, start: uint1_t, cancel: uint1_t,
              take: uint1_t) -> x_pixels_t:
    phase: Reg[uint3_t] = 0  # idle, accept, solid, text start, text stream, validate
    instruction: Reg[x_command_t]
    solid_remaining: Reg[uint11_t] = 0
    produced: Reg[uint12_t] = 0
    span_end: Reg[uint12_t] = 0
    clip_end: Reg[uint12_t] = 0
    text_base: Reg[uint12_t] = 0
    stop_text: Reg[uint1_t] = 0
    fault: Reg[uint1_t] = 0
    finished: Reg[uint1_t] = 0
    state: uint3_t = phase
    ins: x_command_t = instruction
    old_remaining: uint11_t = solid_remaining
    old_produced: uint12_t = produced
    old_span_end: uint12_t = span_end
    old_clip_end: uint12_t = clip_end
    old_text_base: uint12_t = text_base
    old_fault: uint1_t = fault
    old_finished: uint1_t = finished
    old_stop: uint1_t = stop_text
    stop_text = 0
    finished = 0
    active: uint1_t = ready & (~start) & (~cancel)
    asking: uint1_t = (state == 1) & active
    # A mask slot cuts the child's ready/valid boundary. Geometry and clipping
    # have separate pipeline stages. The final slot holds
    # clipped output so clipping cannot feed retirement arithmetic in the same
    # cycle. Each slot holds its data under downstream backpressure.
    mask_x: Reg[uint11_t] = 0
    mask_count: Reg[uint4_t] = 0
    mask_bits: Reg[uint8_t] = 0
    mask_valid: Reg[uint1_t] = 0
    geometry_left: Reg[uint12_t] = 0
    geometry_right: Reg[uint12_t] = 0
    geometry_origin: Reg[uint11_t] = 0
    geometry_bits: Reg[uint8_t] = 0
    geometry_valid: Reg[uint1_t] = 0
    clipped_bits: Reg[uint8_t] = 0
    clipped_count: Reg[uint4_t] = 0
    clipped_row_end: Reg[uint12_t] = 0
    clipped_last: Reg[uint1_t] = 0
    clipped_valid: Reg[uint1_t] = 0
    row_finished: Reg[uint1_t] = 0
    saved_x: uint11_t = mask_x
    saved_count: uint4_t = mask_count
    saved_bits: uint8_t = mask_bits
    saved_valid: uint1_t = mask_valid
    saved_left: uint12_t = geometry_left
    saved_right: uint12_t = geometry_right
    saved_origin: uint11_t = geometry_origin
    saved_geometry_bits: uint8_t = geometry_bits
    saved_geometry_valid: uint1_t = geometry_valid
    saved_clipped_bits: uint8_t = clipped_bits
    saved_clipped_count: uint4_t = clipped_count
    saved_clipped_row_end: uint12_t = clipped_row_end
    saved_clipped_last: uint1_t = clipped_last
    saved_clipped_valid: uint1_t = clipped_valid
    saved_finished: uint1_t = row_finished
    child_take: uint1_t = (state == 4) & (~saved_valid)
    text = text_pixels(config, ready, text_data, font_a, font_b, uint6_t(ins.row_y),
        ins.text_start, ins.text_end, ins.text_width, (state == 3) & (~cancel) & (~start) & ready,
        cancel | start | old_stop, child_take)
    left: uint12_t = uint12_t(saved_x)
    right: uint12_t = left + uint12_t(saved_count)
    clip_left: uint12_t = uint12_t(ins.skip)
    clip_right: uint12_t = old_clip_end
    if left < clip_left:
        left = clip_left
    if right > clip_right:
        right = clip_right
    visible: uint1_t = saved_right > saved_left
    bits: uint8_t = saved_clipped_bits
    count: uint4_t = saved_clipped_count
    layer: uint6_t = ins.layer
    background: uint6_t = ins.background
    offer: uint1_t = (state == 4) & saved_clipped_valid
    # Bounds end at a register before visibility, delta/shift and retirement.
    if (state == 4) & saved_valid & (~saved_geometry_valid):
        geometry_left = left
        geometry_right = right
        geometry_origin = saved_x
        geometry_bits = saved_bits
        geometry_valid = 1
        mask_valid = 0
    if (state == 4) & saved_geometry_valid & (~saved_clipped_valid):
        geometry_valid = 0
        clipped_bits = uint8_t(saved_geometry_bits >> uint3_t(saved_left-uint12_t(saved_origin)))
        clipped_count = uint4_t(saved_right-saved_left)
        # The text origin can be left of x=0. Adding the text-relative
        # endpoint to its modular row base recovers the visible row coordinate.
        clipped_row_end = old_text_base + saved_right
        clipped_last = saved_right == old_clip_end
        clipped_valid = visible
    if (state == 4) & text.valid & child_take:
        mask_x = text.x
        mask_count = text.count
        mask_bits = text.bits
        mask_valid = 1
    if (state == 4) & text.done:
        row_finished = 1
    if state == 2:
        count = 8
        if old_remaining < 8:
            count = uint4_t(old_remaining)
        bits = 0
        if ins.op == TEXT:
            layer = ins.background
        background = layer
        # Only a validated nonempty span can enter the solid state.
        offer = 1
    offer = offer & active
    if (state == 1) & command_valid:
        # The state transition below qualifies these registers. Capturing
        # unqualified payload is harmless and keeps start/cancel off its enable.
        instruction = command
        solid_remaining = command.length
        span_end = old_produced + uint12_t(command.length)
        clip_end = uint12_t(command.skip) + uint12_t(command.length)
        text_base = old_produced - uint12_t(command.skip)
    if start & ready:
        phase = 1
        produced = 0
        fault = 0
        mask_valid = 0
        geometry_valid = 0
        clipped_valid = 0
    elif cancel | (~ready):
        phase = 0
        mask_valid = 0
        geometry_valid = 0
        clipped_valid = 0
    elif (state == 1) & command_valid:
        # Validate the stored endpoints in the next cycle.
        phase = 5
    elif state == 5:
        if ins.op == END:
            finished = 1
            phase = 0
            if old_produced != uint12_t(row_width):
                fault = 1
        elif (ins.length == 0) | (old_span_end > uint12_t(row_width)):
            fault = 1
            phase = 0
        elif ins.op == SOLID:
            phase = 2
        elif ins.op == TEXT:
            if (old_clip_end > uint12_t(ins.text_width)) | (ins.text_start > ins.text_end):
                fault = 1
                phase = 0
            elif ins.row_y >= 32:
                phase = 2
            else:
                phase = 3
        else:
            fault = 1
            phase = 0
    elif (state == 2) & take:
        if old_remaining <= 8:
            produced = old_span_end
            phase = 1
        else:
            solid_remaining = old_remaining - uint11_t(8)
            produced = old_produced + uint12_t(8)
    elif state == 3:
        phase = 4
        mask_valid = 0
        geometry_valid = 0
        clipped_valid = 0
        row_finished = 0
    elif state == 4:
        if text.error:
            fault = 1
            phase = 0
        elif saved_clipped_valid & take:
            produced = saved_clipped_row_end
            clipped_valid = 0
            if saved_clipped_last:
                mask_valid = 0
                geometry_valid = 0
                stop_text = 1
                phase = 1
        elif saved_finished & (~saved_valid) & (~saved_geometry_valid) & (~saved_clipped_valid):
            # The normal path ends when the final clipped packet retires.
            fault = 1
            phase = 0
    return x_pixels_t(command_ready=asking, text_address=text.text_address,
        font_address_a=text.font_address_a, font_address_b=text.font_address_b,
        valid=offer, bits=bits, count=count, layer=layer, background=background,
        x=old_produced, done=old_finished, error=old_fault,
        font_enable=uint1_t(0), fault_kind=uint4_t(0))
