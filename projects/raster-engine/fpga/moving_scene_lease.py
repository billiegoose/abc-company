# pyright: reportInvalidTypeForm=none
"""Frame-scoped ownership of immutable moving-renderer assets.

The CPU publishes a grant and holds the selected scene identity until the
pixel domain has acknowledged receipt and subsequent natural frame drain.
A stale idle acknowledgement cannot release a newly granted scene.
"""
from pypeline import *
from hardware.ram_ownership import synchronize_bit


@struct
class scene_lease_t(NamedTuple):
    held: uint1_t
    permit: uint1_t
    generation: uint32_t


@hw_func
def scene_lease(want: uint1_t, generation: uint32_t,
                pixel_ack: uint1_t) -> scene_lease_t:
    # 0: CPU owns assets, 1: grant awaiting receipt, 2: granted,
    # 3: grant withdrawn, awaiting acknowledged natural frame completion.
    phase: Reg[uint2_t] = 0
    selected: Reg[uint32_t] = 0
    state: uint2_t = phase
    old_generation: uint32_t = selected
    ack: uint1_t = synchronize_bit(pixel_ack)
    if state == 0:
        if want:
            selected = generation
            phase = 1
    elif state == 1:
        if ack:
            phase = 2
    elif state == 2:
        if not want:
            phase = 3
    elif not ack:
        phase = 0
    # Block mutations even on the edge that grants a scene. A newly queued
    # generation is not the active generation until ownership is obtained.
    return scene_lease_t(held=(state != 0) | want,
        permit=(state == 1) | (state == 2),generation=old_generation)
