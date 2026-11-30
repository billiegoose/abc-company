# pyright: reportInvalidTypeForm=none
"""Qualification-only stimulus for the real production scene lease.

No asset writes, resets, forced completions, cancellation or recovery.
The monitor observes the lease and sticky production fault indicators.
A completed test leaves the production scene continuously admitted.
"""
from pypeline import *


@struct
class lease_probe_t(NamedTuple):
    want: uint1_t
    cycles: uint5_t
    passed: uint1_t
    failed: uint1_t


def make_lease_probe(on_clocks=(1 << 25) + 137, off_clocks=(1 << 24) + 71,
                     rounds=16, timeout_clocks=(1 << 27)-1):
    assert 0 < on_clocks < timeout_clocks < (1 << 27)
    assert 0 < off_clocks < timeout_clocks
    assert 0 < rounds < 32

    @hw_func
    def probe(ready: uint1_t, held: uint1_t, permit: uint1_t,
              visible: uint1_t, ack: uint1_t, writes: uint1_t,
              fault: uint1_t) -> lease_probe_t:
        # 0: initial admission; 1: on dwell; 2: await natural release;
        # 3: off dwell; 4: await new admission; 5: complete.
        phase: Reg[uint3_t] = 0
        elapsed: Reg[uint27_t] = 0
        cycles: Reg[uint5_t] = 0
        admitted: Reg[uint1_t] = 0
        failed: Reg[uint1_t] = 0
        state: uint3_t = phase
        age: uint27_t = elapsed
        count: uint5_t = cycles
        old_failed: uint1_t = failed
        want: uint1_t = (state != 2) & (state != 3)
        healthy_grant: uint1_t = ready & held & permit & visible & ack
        released: uint1_t = (~held) & (~permit) & (~visible) & (~ack)
        if fault | (admitted & ((~ready) | writes)):
            failed = 1
        if (state != 5) & (~old_failed):
            if age == timeout_clocks:
                failed = 1
            else:
                elapsed = age + 1
            if state == 0:
                if healthy_grant:
                    admitted = 1
                    phase = 1
                    elapsed = 0
            elif state == 1:
                if age == on_clocks-1:
                    phase = 2
                    elapsed = 0
            elif state == 2:
                if released:
                    phase = 3
                    elapsed = 0
            elif state == 3:
                if not released:
                    failed = 1
                if age == off_clocks-1:
                    phase = 4
                    elapsed = 0
            elif state == 4:
                if healthy_grant:
                    cycles = count + 1
                    elapsed = 0
                    if count == rounds-1:
                        phase = 5
                    else:
                        phase = 1
        # Failure is diagnostic and terminal; never retry or force release.
        return lease_probe_t(want=want, cycles=count,
            passed=(state == 5) & (~old_failed), failed=old_failed)
    return probe
