# pyright: reportInvalidTypeForm=none
"""UART 8-N-1 TX transition shared by transport and queued-echo policies."""
from pypeline import *


@struct
class uart_tx_state_t(NamedTuple):
    state: uint2_t
    timer: uint16_t
    bit: uint3_t
    shift: uint8_t


@hw_func
def uart_tx_line(state: uint2_t, shift: uint8_t) -> uint1_t:
    line: uint1_t = 1
    if state == 1:
        line = 0
    elif state == 2:
        line = shift[0]
    return line


def make_uart_tx_step(divisor):
    if not 4 <= divisor <= 65535:
        raise ValueError('UART divisor must fit 16 bits and allow start verification')

    @hw_func
    def step(state: uint2_t, timer: uint16_t, bit: uint3_t, shift: uint8_t,
             launch: uint1_t, data: uint8_t) -> uart_tx_state_t:
        if state == 0:
            if launch:
                shift = data
                bit = 0
                timer = 0
                state = 1
        elif state == 1:
            if timer >= divisor - 1:
                timer = 0
                state = 2
            else:
                timer = timer + 1
        elif state == 2:
            if timer >= divisor - 1:
                timer = 0
                shift = shift >> 1
                if bit == 7:
                    state = 3
                else:
                    bit = bit + 1
            else:
                timer = timer + 1
        else:
            if timer >= divisor - 1:
                timer = 0
                state = 0
            else:
                timer = timer + 1
        return uart_tx_state_t(state=state, timer=timer, bit=bit, shift=shift)

    return step
