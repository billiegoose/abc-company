# pyright: reportInvalidTypeForm=none
"""First-fault capture and a four-digit, active-low hexadecimal display."""

from pypeline import *
from hardware.seven_segment_glyphs import hex_to_segments


@struct
class first_fault_t(NamedTuple):
    written: uint1_t
    value: uint16_t


@hw_func
def capture_first_fault(write_enable: uint1_t, write_value: uint16_t) -> first_fault_t:
    """Sample a synchronous write on the rising edge and keep it until reconfiguration."""
    written: Reg[uint1_t] = 0
    value: Reg[uint16_t] = 0

    result = first_fault_t(written=written, value=value)
    if write_enable and not written:
        value = write_value
        written = 1
    return result


@struct
class fault_display_t(NamedTuple):
    anodes: uint4_t
    segments: uint7_t


@hw_func
def fault_reporter(write_enable: uint1_t, write_value: uint16_t) -> fault_display_t:
    """Display the first write, with AN0 at the right and segment bits A through G.

    Drive enable and value together from the reporter's clock domain. The scan
    refreshes all four digits every 65,536 clocks (about 0.66 ms at 100 MHz).
    """
    scan: Reg[uint16_t] = 0
    anodes: Reg[uint4_t] = 0xf
    segments: Reg[uint7_t] = 0x7f

    fault = capture_first_fault(write_enable, write_value)
    result = fault_display_t(anodes=anodes, segments=segments)

    digit: uint2_t = scan[15:14]
    slot: uint14_t = scan[13:0]
    nibble: uint4_t = uint4_t(fault.value >> (uint4_t(digit) << 2))
    segments = ~hex_to_segments(nibble)

    # Before the first write, scan stays at zero. Blank both sides of each
    # digit boundary so the shared segment pins settle before enabling a digit.
    anodes = 0xf
    after_start: uint1_t = slot != uint14_t(0)
    before_end: uint1_t = slot != uint14_t(0x3fff)
    if after_start & before_end:
        anodes = ~(uint4_t(1) << digit)
    if fault.written:
        scan = scan + 1

    return result
