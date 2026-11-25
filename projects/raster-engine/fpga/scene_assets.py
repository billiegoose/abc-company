# pyright: reportInvalidTypeForm=none
"""Addressed font/scene consumers; only the file arbiter touches QSPI.

Each refresh reopens its name. An unchanged content ID completes without RAM
writes. Changed assets are preflighted first; scene replacement uses its existing
single RAM bank and blanks scanout during copy, publishing at a frame boundary.
"""
from pypeline import *
from hardware.file_bus import file_command_t, file_port_t, FILESYSTEM, OPEN, READ
from hardware.mini_filesystem import TYPE_FONT, TYPE_SCENE, uint128_t
from hardware.font_v2.loader import consume_font_word, font_v2_load_t
from hardware.font_v2.types import font_v2_config_t, packed_font_config_t
from hardware.font_v2.repack import repack_font, repack_result_t, supports_packed_font
from hardware.font_v2.repack import packed_config_fields
from fpga.demand_layout_hw import demand_layout_signature, layout_step_hw
from fpga.scene_loader import load_scene, assets_t
from fpga.font_v2 import SCENE_FLASH_BASE
from fpga.scene_compile import EVENTS_OFFSET, EVENT_CAPACITY


@struct
class font_client_t(NamedTuple):
    command: file_command_t
    font: font_v2_load_t
    packed_config: packed_font_config_t
    font_layout: uint32_t
    packing: repack_result_t
    busy: uint1_t
    done: uint1_t


@struct
class scene_client_t(NamedTuple):
    command: file_command_t
    assets: assets_t
    busy: uint1_t
    done: uint1_t
    error: uint1_t


@hw_func
def load_shared_font(port: file_port_t, blank_start: uint1_t, blank_deadline: uint1_t,
                     reload: uint1_t, clear_error: uint1_t, copy_granted: uint1_t = 1,
                     packed: uint1_t = 0, raw_response: uint36_t = 0) -> font_client_t:
    phase: Reg[uint4_t] = 1  # idle, open/send/wait, preflight, blank, copy, finish
    active_config: Reg[font_v2_config_t]
    active_layout: Reg[uint32_t] = 0
    active_fallback: Reg[uint3_t] = 0
    active_ready: Reg[uint1_t] = 0
    active_digest: Reg[uint128_t] = 0
    candidate_digest: Reg[uint128_t] = 0
    metadata_bad: Reg[uint1_t] = 1
    unchanged: Reg[uint1_t] = 0
    error: Reg[uint1_t] = 0
    runtime_copy: Reg[uint1_t] = 0
    word: Reg[uint32_t] = 0
    byte_index: Reg[uint2_t] = 0
    word_valid: Reg[uint1_t] = 0
    assembled: Reg[uint32_t] = 0
    parse_word: Reg[uint32_t] = 0
    parse_valid: Reg[uint1_t] = 0
    cycle: uint4_t = phase
    saved_ready: uint1_t = active_ready
    saved_config: font_v2_config_t = active_config
    saved_layout: uint32_t = active_layout
    saved_fallback: uint3_t = active_fallback
    saved_error: uint1_t = error
    saved_metadata_bad: uint1_t = metadata_bad
    saved_unchanged: uint1_t = unchanged
    metadata_bad = port.file.error | (~port.file.opened) | (port.file.object_type != TYPE_FONT) | (port.file.length != 4256)
    unchanged = active_ready & (port.digest == active_digest)
    reset: uint1_t = (cycle == 3) | (cycle == 6)
    parsed = consume_font_word(parse_word, parse_valid, uint1_t(0), reset)
    parse_word = word
    parse_valid = word_valid
    word_valid = 0
    reading: uint1_t = (cycle == 4) | (cycle == 7)
    if reading & port.file.valid:
        assembled = assembled | (uint32_t(port.file.data) << (uint5_t(byte_index) << 3))
        if byte_index == 3:
            word = assembled
            assembled = 0
            word_valid = 1
        byte_index = byte_index + 1
    if reset:
        byte_index = 0
        assembled = 0
        word_valid = 0
        parse_valid = 0
    timed_out: uint1_t = ((cycle == 7) | (cycle == 12)) & runtime_copy & blank_deadline
    packing = repack_font(parsed, raw_response, packed & (cycle == 12), timed_out)
    layout: uint32_t = demand_layout_signature(parsed, reset)
    if cycle == 0:
        if reload:
            phase = 1
    elif cycle == 1:
        if port.ready:
            phase = 2
    elif cycle == 2:
        if not port.file.busy:
            candidate_digest = port.digest
            phase = 11
    elif cycle == 11:
        if saved_metadata_bad:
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
            if packed & (~supports_packed_font(parsed)):
                error = 1
                phase = 8
            else:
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
        if parsed.error | port.file.error | timed_out:
            active_ready = 0
            error = 1
            phase = 8
        elif parsed.ready & (~port.file.busy):
            if packed:
                phase = 12
            else:
                active_config = parsed.config
                active_digest = candidate_digest
                active_ready = 1
                error = 0
                phase = 9
    elif cycle == 12:
        if packing.error | timed_out:
            error = 1
            phase = 8
        elif packing.done:
            active_config = parsed.config
            active_fallback = packing.fallback_crop_high
            active_digest = candidate_digest
            active_layout = layout_step_hw(layout_step_hw(layout, uint32_t(parsed.glyph_count)),
                                          uint32_t(parsed.config.spacing))
            active_ready = 1
            error = 0
            phase = 9
    elif cycle == 8:
        if not port.file.busy:
            phase = 9
    elif cycle == 9:
        if port.ready:
            phase = 0
    if clear_error:
        error = 0
    operation: uint2_t = READ
    if cycle == 1:
        operation = OPEN
    command = file_command_t(valid=port.granted & ((cycle == 1) | (cycle == 3) | ((cycle == 6) & copy_granted)),
        destination=FILESYSTEM, operation=operation, offset=0, length=4256,
        claim=uint1_t(cycle != 0), release=uint1_t(cycle == 9))
    font = font_v2_load_t(config=saved_config, ready=saved_ready, error=saved_error,
        write_enable=uint1_t(cycle == 7) & parsed.write_enable & (~timed_out) & (~port.file.error),
        write_address=parsed.write_address, write_data=parsed.write_data)
    return font_client_t(command=command, font=font,
        packed_config=packed_config_fields(saved_config, saved_fallback), font_layout=saved_layout,
        packing=packing, busy=uint1_t(cycle != 0), done=uint1_t(cycle == 9) & port.ready)


@hw_func
def load_shared_scene(port: file_port_t, blank_start: uint1_t,
                      reload: uint1_t, clear_error: uint1_t) -> scene_client_t:
    phase: Reg[uint4_t] = 1
    active_ready: Reg[uint1_t] = 0
    active_count: Reg[uint13_t] = 0
    active_digest: Reg[uint128_t] = 0
    candidate_digest: Reg[uint128_t] = 0
    metadata_bad: Reg[uint1_t] = 1
    unchanged: Reg[uint1_t] = 0
    error: Reg[uint1_t] = 0
    runtime_copy: Reg[uint1_t] = 0
    pending: Reg[uint1_t] = 0
    sent: Reg[uint1_t] = 0
    offset: Reg[uint24_t] = 0
    event_bytes: Reg[uint24_t] = 0
    expected_length: Reg[uint24_t] = 0
    length_error: Reg[uint1_t] = 1
    saved_event_bytes: uint24_t = event_bytes
    saved_expected_length: uint24_t = expected_length
    saved_length_error: uint1_t = length_error
    cycle: uint4_t = phase
    saved_ready: uint1_t = active_ready
    saved_count: uint13_t = active_count
    saved_error: uint1_t = error
    saved_metadata_bad: uint1_t = metadata_bad
    saved_unchanged: uint1_t = unchanged
    metadata_bad = port.file.error | (~port.file.opened) | (port.file.object_type != TYPE_SCENE) | (port.file.length < EVENTS_OFFSET) | (port.file.length > EVENTS_OFFSET + EVENT_CAPACITY * 10)
    unchanged = active_ready & (port.digest == active_digest)
    transfer: uint1_t = (cycle == 4) | (cycle == 7)
    received: uint1_t = transfer & pending & sent & port.file.valid
    reset: uint1_t = (cycle == 3) | (cycle == 6)
    parsed: Reg[assets_t]
    load: assets_t = parsed
    parsed = load_scene(transfer & (~pending), received, port.file.data, reset)
    # The parser publishes event_count in the header, thousands of byte reads
    # before READY. Pipeline length validation independently of phase/control
    # decoding; an inferred multiply/add/compare chain misses the pixel clock.
    count: uint24_t = load.event_count
    event_bytes = (count << 3) + (count << 1)
    expected_length = uint24_t(EVENTS_OFFSET) + saved_event_bytes
    length_error = saved_expected_length != port.file.length
    valid: uint1_t = 0
    operation: uint2_t = READ
    command_offset: uint24_t = offset
    if cycle == 1:
        valid = port.granted
        operation = OPEN
    elif transfer & pending & (~sent):
        valid = 1
        if port.ready:
            sent = 1
    if received:
        pending = 0
        sent = 0
    if transfer & load.request:
        pending = 1
        sent = 0
        offset = uint24_t(load.address - SCENE_FLASH_BASE)
    if reset:
        pending = 0
        sent = 0
    if cycle == 0:
        if reload:
            phase = 1
    elif cycle == 1:
        if port.ready:
            phase = 2
    elif cycle == 2:
        if not port.file.busy:
            candidate_digest = port.digest
            phase = 11
    elif cycle == 11:
        if saved_metadata_bad:
            error = 1
            phase = 9
        elif saved_unchanged:
            error = 0
            phase = 9
        else:
            phase = 3
    elif cycle == 3:
        phase = 4
    elif cycle == 4:
        if load.error | port.file.error:
            error = 1
            phase = 8
        elif load.ready & (~port.file.busy):
            if saved_length_error:
                error = 1
                phase = 9
            else:
                phase = 5
    elif cycle == 5:
        if (~active_ready) | blank_start:
            runtime_copy = active_ready
            active_ready = 0
            phase = 6
    elif cycle == 6:
        phase = 7
    elif cycle == 7:
        if load.error | port.file.error:
            active_ready = 0
            error = 1
            phase = 8
        elif load.ready & (~port.file.busy):
            active_count = load.event_count
            phase = 10
    elif cycle == 8:
        pending = 0
        sent = 0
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
    command = file_command_t(valid=valid, destination=FILESYSTEM, operation=operation,
        offset=command_offset, length=1, claim=uint1_t(cycle != 0), release=uint1_t(cycle == 9))
    writing: uint1_t = cycle == 7
    assets = assets_t(request=0, address=0, ready=saved_ready,
        error=saved_error & (~saved_ready), palette_write=writing & load.palette_write,
        row_write=writing & load.row_write, event_write=writing & load.event_write,
        font_write=0, index=load.index, part=load.part, data=load.data,
        event_count=saved_count, font_count=0, font_index_base=0)
    return scene_client_t(command=command, assets=assets, busy=uint1_t(cycle != 0),
                          done=uint1_t(cycle == 9) & port.ready, error=saved_error)


@struct
class reload_status_t(NamedTuple):
    busy: uint1_t
    done: uint1_t


@hw_func
def collect_reload(reload: uint1_t, font_done: uint1_t, scene_done: uint1_t) -> reload_status_t:
    pending: Reg[uint2_t] = 3
    active: Reg[uint1_t] = 1
    saved_pending: uint2_t = pending
    done: uint1_t = active & (saved_pending == 0)
    if done:
        active = 0
    if font_done:
        pending = pending & 2
    if scene_done:
        pending = pending & 1
    if reload:
        pending = 3
        active = 1
        done = 0
    return reload_status_t(busy=active, done=done)
