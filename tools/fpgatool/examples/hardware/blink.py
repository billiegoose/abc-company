# pyright: reportInvalidTypeForm=none
"""Compile-time parameterized, board-independent square-wave generator."""
from fractions import Fraction
from pypeline import *


def make_blink(clock_hz, period_seconds):
    """Create a 50% duty-cycle blinker with an exactly representable period."""
    if type(clock_hz) is not int or clock_hz <= 0:
        raise ValueError("clock_hz must be a positive integer")
    half = Fraction(str(period_seconds)) * clock_hz / 2
    if half < 1 or half.denominator != 1:
        raise ValueError("half-period must be a positive integer number of cycles")
    half_cycles = int(half)
    counter_t = make_uint_t(max(1, (half_cycles - 1).bit_length()))

    @hw_func
    def blink() -> uint1_t:
        counter: Reg[counter_t] = 0
        led: Reg[uint1_t] = 0
        if counter == half_cycles - 1:
            led = ~led
            counter = 0
        else:
            counter = counter + 1
        return led

    return blink
