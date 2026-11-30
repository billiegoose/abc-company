# pyright: reportInvalidTypeForm=none
"""Publish an already validated packed RFV2 image under the frame lease.

The loader owns staging memory; the renderer owns active memory. This
controller never retires the active font for a rejected candidate. Once
exclusive ownership is obtained, copy every word, check the synchronous
response sequence, and publish configuration only after the final write.
"""
from pypeline import *
from hardware.font_v2.types import packed_font_config_t


@struct
class font_ram_response_t(NamedTuple):
    valid: uint1_t
    address: uint10_t
    data: uint36_t


@struct
class font_commit_t(NamedTuple):
    ready: uint1_t
    config: packed_font_config_t
    layout: uint32_t
    retiring: uint1_t
    busy: uint1_t
    published: uint1_t
    error: uint1_t
    read: uint1_t
    read_address: uint10_t
    write: uint1_t
    write_address: uint10_t
    write_data: uint36_t


@hw_func
def commit_font_ram(submit: uint1_t, candidate_config: packed_font_config_t,
                    candidate_layout: uint32_t, response: font_ram_response_t,
                    retire_window: uint1_t, copy_granted: uint1_t,
                    clear_error: uint1_t) -> font_commit_t:
    # 0 idle, 1 pending safe retirement, 2 draining lease,
    # 3 replay, 4 publish (the final write has already reached RAM).
    phase: Reg[uint3_t] = 0
    ready: Reg[uint1_t] = 0
    config: Reg[packed_font_config_t]
    layout: Reg[uint32_t] = 0
    staged_config: Reg[packed_font_config_t]
    staged_layout: Reg[uint32_t] = 0
    sent: Reg[uint11_t] = 0
    received: Reg[uint11_t] = 0
    elapsed: Reg[uint12_t] = 0
    error: Reg[uint1_t] = 0
    state: uint3_t = phase
    old_ready: uint1_t = ready
    old_config: packed_font_config_t = config
    old_layout: uint32_t = layout
    old_error: uint1_t = error
    next_read: uint11_t = sent
    next_write: uint11_t = received
    read: uint1_t = (state == 3) & (next_read < 1024)
    write: uint1_t = 0
    if clear_error:
        error = 0
    if state == 0:
        if submit:
            error = 0
            # Cold boot may select any valid layout. A hot update cannot
            # invalidate a scene compiled against the currently active font.
            if old_ready & (candidate_layout != old_layout):
                error = 1
            else:
                staged_config = candidate_config
                staged_layout = candidate_layout
                phase = 1
    elif state == 1:
        if (~old_ready) | retire_window:
            phase = 2
    elif state == 2:
        if copy_granted:
            sent = 0
            received = 0
            elapsed = 0
            phase = 3
    elif state == 3:
        # An interrupted destructive replay cannot restore the old font.
        # Fail closed rather than ever admitting a partially written image.
        if elapsed == 2047:
            ready = 0
            error = 1
            phase = 0
        else:
            elapsed = elapsed + 1
            if read:
                sent = next_read + 1
            if response.valid:
                if (next_write >= next_read) | (next_write >= 1024) | (response.address != uint10_t(next_write)):
                    ready = 0
                    error = 1
                    phase = 0
                else:
                    write = 1
                    received = next_write + 1
                    if next_write == 1023:
                        phase = 4
    elif state == 4:
        config = staged_config
        layout = staged_layout
        ready = 1
        phase = 0
    return font_commit_t(ready=old_ready, config=old_config, layout=old_layout,
        retiring=(state >= 2), busy=(state != 0), published=(state == 4),
        error=old_error, read=read, read_address=uint10_t(next_read),
        write=write, write_address=uint10_t(next_write), write_data=response.data)
