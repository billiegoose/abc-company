# pyright: reportInvalidTypeForm=none
"""Named RD03 file client: preflight, copy while disabled, publish in vblank."""
from pypeline import *
from hardware.file_bus import file_command_t, file_port_t, FILESYSTEM, OPEN, READ
from hardware.mini_filesystem import TYPE_SCENE, uint128_t
from fpga.demand_loader import consume_scene_byte, demand_load_t


@struct
class demand_client_t(NamedTuple):
    command: file_command_t
    assets: demand_load_t
    busy: uint1_t
    done: uint1_t
    error: uint1_t


@hw_func
def load_shared_demand(port: file_port_t, blank_start: uint1_t,
                       reload: uint1_t, clear_error: uint1_t, copy_granted: uint1_t = 1) -> demand_client_t:
    phase: Reg[uint4_t] = 1
    active_ready: Reg[uint1_t] = 0
    active_edges: Reg[uint10_t] = 0
    active_texts: Reg[uint7_t] = 0
    active_codepoints: Reg[uint12_t] = 0
    active_layout: Reg[uint32_t] = 0
    active_digest: Reg[uint128_t] = 0
    candidate_digest: Reg[uint128_t] = 0
    candidate_length: Reg[uint16_t] = 0
    metadata_bad: Reg[uint1_t] = 1
    unchanged: Reg[uint1_t] = 0
    runtime_copy: Reg[uint1_t] = 0
    error: Reg[uint1_t] = 0
    cycle: uint4_t = phase
    saved_ready: uint1_t = active_ready
    saved_edges: uint10_t = active_edges
    saved_texts: uint7_t = active_texts
    saved_codepoints: uint12_t = active_codepoints
    saved_layout: uint32_t = active_layout
    saved_bad: uint1_t = metadata_bad
    saved_unchanged: uint1_t = unchanged
    saved_error: uint1_t = error
    metadata_bad = port.file.error | (~port.file.opened) | (port.file.object_type != TYPE_SCENE) | (port.file.length < 5376) | (port.file.length > 21756)
    unchanged = active_ready & (port.digest == active_digest)
    resetting: uint1_t = (cycle == 3) | (cycle == 6)
    reading: uint1_t = (cycle == 4) | (cycle == 7)
    # Keep record validation out of the client's phase/ownership feedback.
    # Carry data, write strobes, counts, ready and error through one boundary.
    parsed_pipeline: Reg[demand_load_t]
    parsed: demand_load_t = parsed_pipeline
    parsed_pipeline = consume_scene_byte(port.file.data, reading & port.file.valid,
        reading & port.file.error, resetting, candidate_length)
    if cycle == 0:
        if reload:
            phase = 1
    elif cycle == 1:
        if port.ready:
            phase = 2
    elif cycle == 2:
        if not port.file.busy:
            candidate_digest = port.digest
            candidate_length = uint16_t(port.file.length)
            phase = 11
    elif cycle == 11:
        if saved_bad:
            error = 1
            phase = 9
        elif saved_unchanged:
            error = 0
            phase = 9
        else:
            phase = 3
    elif cycle == 3:
        if port.ready:
            phase = 4
    elif cycle == 4:
        if parsed.error | port.file.error:
            error = 1
            phase = 8
        elif parsed.ready & (~port.file.busy):
            phase = 5
    elif cycle == 5:
        if (~active_ready) | blank_start:
            runtime_copy = active_ready
            active_ready = 0
            phase = 6
    elif cycle == 6:
        if port.ready & copy_granted:
            phase = 7
    elif cycle == 7:
        if parsed.error | port.file.error:
            active_ready = 0
            error = 1
            phase = 8
        elif parsed.ready & (~port.file.busy):
            active_edges = parsed.edge_count
            active_texts = parsed.text_count
            active_codepoints = parsed.codepoint_count
            active_layout = parsed.font_layout
            phase = 10
    elif cycle == 8:
        if not port.file.busy:
            phase = 9
    elif cycle == 9:
        if port.ready:
            phase = 0
    elif cycle == 10:
        if (~runtime_copy) | blank_start:
            active_ready = 1
            active_digest = candidate_digest
            error = 0
            phase = 9
    if clear_error:
        error = 0
    operation: uint2_t = READ
    if cycle == 1:
        operation = OPEN
    command = file_command_t(valid=port.granted & ((cycle == 1) | (cycle == 3) | ((cycle == 6) & copy_granted)),
        destination=FILESYSTEM, operation=operation, offset=0,
        length=uint24_t(candidate_length), claim=uint1_t(cycle != 0), release=uint1_t(cycle == 9))
    copying: uint1_t = cycle == 7
    assets = demand_load_t(ready=saved_ready, error=saved_error & (~saved_ready),
        palette_write=copying & parsed.palette_write,
        edge_write=copying & parsed.edge_write, text_write=copying & parsed.text_write,
        codepoint_write=copying & parsed.codepoint_write, index=parsed.index,
        data=parsed.data, edge_count=saved_edges, text_count=saved_texts,
        codepoint_count=saved_codepoints, font_layout=saved_layout)
    return demand_client_t(command=command, assets=assets, busy=uint1_t(cycle != 0),
        done=uint1_t(cycle == 9) & port.ready, error=saved_error)
