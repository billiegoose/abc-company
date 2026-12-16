# pyright: reportInvalidTypeForm=none
# pyright: reportUndefinedVariable=none
"""Translate logical display signals into the Basys 3 pin levels."""

from pypeline import hw_func, uint1_t, uint2_t, uint4_t, uint7_t
import fpgatool_board.basys3.seven_segment as pins


@hw_func
def drive_mask(segments: uint7_t, decimal: uint1_t, digit_enables: uint4_t):
    """Use active-high inputs. A zero digit mask disables every digit."""
    pins.AN0 = ~digit_enables[0]
    pins.AN1 = ~digit_enables[1]
    pins.AN2 = ~digit_enables[2]
    pins.AN3 = ~digit_enables[3]
    pins.CA = ~segments[0]
    pins.CB = ~segments[1]
    pins.CC = ~segments[2]
    pins.CD = ~segments[3]
    pins.CE = ~segments[4]
    pins.CF = ~segments[5]
    pins.CG = ~segments[6]
    pins.DP = ~decimal


@hw_func
def drive(segments: uint7_t, decimal: uint1_t, digit: uint2_t):
    """Drive one digit (0 is rightmost). Bit 0 is segment A. A 1 lights a segment or point."""
    digit_enables: uint4_t = uint4_t(1) << digit
    drive_mask(segments, decimal, digit_enables)
