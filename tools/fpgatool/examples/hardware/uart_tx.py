# pyright: reportInvalidTypeForm=none
"""UART 8-N-1 TX transition shared by transport and queued-echo policies."""
from pypeline import *


@struct
class uart_tx_state_t(NamedTuple):
    phase_value: uint2_t
    ticks_value: uint16_t
    index_value: uint3_t
    payload_value: uint8_t


@hw_func
def uart_tx_line(phase_value: uint2_t, payload_value: uint8_t) -> uint1_t:
    line: uint1_t = 1
    if phase_value == 1:
        line = 0
    elif phase_value == 2:
        line = payload_value[0]
    return line


def make_uart_tx_step(divisor):
    if not 4 <= divisor <= 65535:
        raise ValueError('UART divisor must fit 16 bits and allow start verification')

    @hw_func
    def step(phase_value: uint2_t, ticks_value: uint16_t, index_value: uint3_t, payload_value: uint8_t,
             launch: uint1_t, data: uint8_t) -> uart_tx_state_t:
        if phase_value == 0:
            if launch:
                payload_value = data
                index_value = 0
                ticks_value = 0
                phase_value = 1
        elif phase_value == 1:
            if ticks_value >= divisor - 1:
                ticks_value = 0
                phase_value = 2
            else:
                ticks_value = ticks_value + 1
        elif phase_value == 2:
            if ticks_value >= divisor - 1:
                ticks_value = 0
                payload_value = payload_value >> 1
                if index_value == 7:
                    phase_value = 3
                else:
                    index_value = index_value + 1
            else:
                ticks_value = ticks_value + 1
        else:
            if ticks_value >= divisor - 1:
                ticks_value = 0
                phase_value = 0
            else:
                ticks_value = ticks_value + 1
        return uart_tx_state_t(phase_value=phase_value, ticks_value=ticks_value, index_value=index_value, payload_value=payload_value)

    return step
