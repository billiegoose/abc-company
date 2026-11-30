# pyright: reportInvalidTypeForm=none
"""Qualification controller for two named RDC1 files and one production loader.

The selected name is immutable throughout an in-flight load. Every switch
must observe a retired lease, real asset writes and a newly admitted frame.
The button supplies a debounced pressed pulse, never auto-repeat.
"""
from pypeline import *


@struct
class scene_switch_t(NamedTuple):
    selection: uint1_t
    reload: uint1_t
    automatic_done: uint1_t
    completed: uint8_t
    failed: uint1_t
    switching: uint1_t


def make_scene_switch(dwell_clocks=74_250_000, automatic_switches=4,
                      timeout_clocks=148_500_000):
    assert 0 < dwell_clocks < timeout_clocks < (1 << 28)
    assert 0 < automatic_switches < 256 and automatic_switches % 2 == 0

    @hw_func
    def switch(pressed: uint1_t, paused: uint1_t, busy: uint1_t,
               done: uint1_t, ready: uint1_t, held: uint1_t,
               permit: uint1_t, visible: uint1_t, ack: uint1_t,
               writes: uint5_t, fault: uint1_t) -> scene_switch_t:
        # 0: initial load; 1: stable scene; 2: issue reload; 3: retire reload.
        phase: Reg[uint2_t] = 0
        selected: Reg[uint1_t] = 0
        elapsed: Reg[uint28_t] = 0
        automatic: Reg[uint8_t] = 0
        completed: Reg[uint8_t] = 0
        failed: Reg[uint1_t] = 0
        pending_press: Reg[uint1_t] = 0
        saw_done: Reg[uint1_t] = 0
        saw_release: Reg[uint1_t] = 0
        saw_writes: Reg[uint5_t] = 0
        state: uint2_t = phase
        age: uint28_t = elapsed
        old_selected: uint1_t = selected
        old_auto: uint8_t = automatic
        old_completed: uint8_t = completed
        old_failed: uint1_t = failed
        admitted: uint1_t = ready & held & permit & visible & ack & (~busy)
        released: uint1_t = (~held) & (~permit) & (~visible) & (~ack)
        auto_done: uint1_t = old_auto == automatic_switches
        launch: uint1_t = (state == 2) & (~paused) & (~old_failed) & (~fault)
        if fault | ((writes != 0) & (held | permit | visible | ack | ready)):
            failed = 1
        if not (old_failed | fault):
            if state == 1:
                # Normal frame boundaries can transiently deassert visible.
                # Launch only from a healthy admission, without treating a
                # natural blanking boundary as a fault.
                if auto_done & pressed:
                    pending_press = 1
                if age < dwell_clocks:
                    elapsed = age + 1
                if ((~auto_done & (age >= dwell_clocks)) | (auto_done & (pending_press | pressed))) & admitted & (~paused):
                    pending_press = 0
                    selected = ~old_selected
                    phase = 2
                    elapsed = 0
                    saw_done = 0
                    saw_release = 0
                    saw_writes = 0
            else:
                if age >= timeout_clocks:
                    failed = 1
                else:
                    elapsed = age + 1
                if state == 2:
                    if launch:
                        phase = 3
                else:
                    if done:
                        saw_done = 1
                    if released:
                        saw_release = 1
                    saw_writes = saw_writes | writes
                    if admitted & saw_done:
                        if (~saw_release) | (saw_writes != 31):
                            failed = 1
                        else:
                            if state == 3:
                                completed = old_completed + 1
                                if not auto_done:
                                    automatic = old_auto + 1
                            phase = 1
                            elapsed = 0
        return scene_switch_t(selection=old_selected, reload=launch,
            automatic_done=auto_done, completed=old_completed,
            failed=old_failed, switching=state != 1)
    return switch
