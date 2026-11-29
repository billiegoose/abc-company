# pyright: reportInvalidTypeForm=none
"""Diagnostic-only first-fault classification for the RDC1 player."""
from pypeline import *


@struct
class pixel_first_fault_t(NamedTuple):
    deadline: uint1_t
    fifo: uint1_t


@hw_func
def pixel_first_fault(deadline: uint1_t, fifo: uint1_t) -> pixel_first_fault_t:
    """Preserve the first pixel fault as mutually exclusive sticky levels.

    Only these single-bit levels cross the clock boundary. A same-cycle tie
    prefers the scheduler, which can cause a downstream packet failure.
    """
    saved: Reg[pixel_first_fault_t]
    old: pixel_first_fault_t = saved
    if not (old.deadline | old.fifo):
        saved = pixel_first_fault_t(deadline=deadline, fifo=fifo & (~deadline))
    return old


@hw_func
def choose_rounded_fault(loader: uint1_t, renderer: uint16_t,
                         deadline: uint1_t, fifo: uint1_t) -> uint16_t:
    """Select an event for the shared first-write reporter at 74.25 MHz."""
    code: uint16_t = 0
    if renderer != 0:
        code = renderer
    elif deadline:
        code = 0x7000
    elif fifo:
        code = 0x8000
    elif loader:
        code = 0x1000
    return code
