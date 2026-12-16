# pyright: reportInvalidTypeForm=none
"""Clocked digit selection for a four-digit multiplexed display."""

from pypeline import Reg, hw_func, make_uint_t, uint2_t


def make_digit_scanner(dwell_bits=14, *, initial_count=0):
    """Select digits 0 through 3 for 2**dwell_bits clocks each.

    initial_count sets the phase of the first scan frame.
    """
    count_bits = dwell_bits + 2
    if dwell_bits < 0 or not 0 <= initial_count < (1 << count_bits):
        raise ValueError('invalid seven-segment scan timing')
    count_t = make_uint_t(count_bits)
    digit_msb = count_bits - 1

    @hw_func
    def scan_digit() -> uint2_t:
        count: Reg[count_t] = initial_count
        digit: uint2_t = count[digit_msb:dwell_bits]
        count = count + 1
        return digit

    return scan_digit
