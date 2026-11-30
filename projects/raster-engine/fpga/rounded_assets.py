# pyright: reportInvalidTypeForm=none
"""Prepare a named RDC1 file, then copy it after the current frame drains."""
from pypeline import *
from hardware.file_bus import FILESYSTEM, OPEN, READ, file_command_t, file_port_t
from hardware.mini_filesystem import TYPE_SCENE, uint128_t
from fpga.demand_assets import demand_client_t
from fpga.demand_loader import consume_scene_byte, demand_load_t, RDC2_MAX_LENGTH
from fpga.rounded_format import CODEPOINTS_OFFSET, MAX_LENGTH, RDC2_CODEPOINTS_OFFSET


@hw_func
def load_rounded_scene(port: file_port_t, reload: uint1_t, clear_error: uint1_t,
                       copy_granted: uint1_t, font_layout: uint32_t,
                       rdc2: uint1_t = 0) -> demand_client_t:
    phase: Reg[uint4_t] = 1
    active: Reg[demand_load_t]
    available: Reg[uint1_t] = 0
    active_digest: Reg[uint128_t] = 0
    candidate_digest: Reg[uint128_t] = 0
    length: Reg[uint16_t] = 0
    offset: Reg[uint16_t] = 0
    waiting: Reg[uint1_t] = 0
    bad: Reg[uint1_t] = 0
    decoded: Reg[demand_load_t]
    cycle: uint4_t = phase
    metadata: demand_load_t = active
    parsed: demand_load_t = decoded
    ready: uint1_t = available
    error: uint1_t = bad
    resetting: uint1_t = (cycle == 3) | (cycle == 6)
    reading: uint1_t = (cycle == 4) | (cycle == 7)
    copying: uint1_t = cycle == 7
    in_flight: uint1_t = waiting
    left: uint16_t = length-offset
    chunk: uint13_t = 4096
    if left < 4096:
        chunk = uint13_t(left)
    port_idle: uint1_t = port.ready & (~port.file.busy)
    issue: uint1_t = reading & (~in_flight) & (left != 0) & port_idle
    minimum_length: uint16_t = CODEPOINTS_OFFSET
    maximum_length: uint16_t = MAX_LENGTH
    if rdc2:
        minimum_length = RDC2_CODEPOINTS_OFFSET
        maximum_length = RDC2_MAX_LENGTH
    decoded = consume_scene_byte(port.file.data, reading & in_flight & port.file.valid,
        reading & port.file.error, resetting, length, uint1_t(1), rdc2)

    if cycle == 0:
        if reload:
            phase = 1
    elif cycle == 1:
        if port.ready:
            phase = 2
    elif cycle == 2:
        if port_idle:
            if port.file.error | (~port.file.opened) | (port.file.object_type != TYPE_SCENE):
                bad = 1
                phase = 9
            elif (port.file.length < minimum_length) | (port.file.length > maximum_length):
                bad = 1
                phase = 9
            elif ready & (port.digest == active_digest):
                bad = 0
                phase = 9
            else:
                candidate_digest = port.digest
                length = uint16_t(port.file.length)
                phase = 3
    elif resetting:
        waiting = 0
        offset = 0
        phase = cycle+1
    elif reading:
        if parsed.error | port.file.error:
            bad = 1
            phase = 8
        elif issue:
            waiting = 1
        elif in_flight & port_idle:
            offset = offset + uint16_t(chunk)
            waiting = 0
        elif parsed.ready & (left == 0):
            if copying:
                active = parsed
                available = 1
                active_digest = candidate_digest
                bad = 0
                phase = 9
            elif (parsed.text_count != 0) & (parsed.font_layout != font_layout):
                bad = 1
                phase = 9
            else:
                # Stop admission of new frames. The existing lease remains
                # held until the pixel side acknowledges its final scanline.
                available = 0
                phase = 5
    elif cycle == 5:
        if copy_granted:
            phase = 6
    elif cycle == 8:
        if not port.file.busy:
            phase = 9
    elif cycle == 9:
        phase = 0
    if clear_error:
        bad = 0

    operation: uint2_t = READ
    if cycle == 1:
        operation = OPEN
    command = file_command_t(valid=((cycle == 1) & port.granted) | issue,
        destination=FILESYSTEM, operation=operation, offset=uint24_t(offset),
        length=chunk, claim=cycle != 0, release=cycle == 9)
    assets = demand_load_t(ready=ready, error=error & (~ready),
        palette_write=copying & parsed.palette_write, edge_write=copying & parsed.edge_write,
        text_write=copying & parsed.text_write, codepoint_write=copying & parsed.codepoint_write,
        index=parsed.index, data=parsed.data, edge_count=metadata.edge_count,
        text_count=metadata.text_count, codepoint_count=metadata.codepoint_count,
        font_layout=metadata.font_layout, curve_write=copying & parsed.curve_write)
    return demand_client_t(command=command, assets=assets, busy=cycle != 0,
        done=cycle == 9, error=error)
