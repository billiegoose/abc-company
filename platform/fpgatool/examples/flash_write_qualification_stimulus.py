# pyright: reportInvalidTypeForm=none
"""One-shot, fixed-value qualification stimulus for volatile write demos.

Never load these demos without a current backup and scratch overlap audit.
The ASCII sequence Q14SAVE! requests one save of BCD 2468 per FPGA load.
This is accidental-trigger mitigation, not authentication or access control.
The existing store owns the address, erase/program sequence and verification.
"""
from pypeline import *
from hardware.uart_rx import make_uart_rx

_rx = make_uart_rx(100.0)


@hw_func
def accept_byte(data: uint8_t, valid: uint1_t, ready: uint1_t) -> uint1_t:
    phase: Reg[uint3_t] = 0
    used: Reg[uint1_t] = 0
    result: uint1_t = 0
    expected: uint8_t = 81  # Q
    if phase == 1:
        expected = 49
    elif phase == 2:
        expected = 52
    elif phase == 3:
        expected = 83
    elif phase == 4:
        expected = 65
    elif phase == 5:
        expected = 86
    elif phase == 6:
        expected = 69
    elif phase == 7:
        expected = 33
    if not ready or used:
        phase = 0
    elif valid:
        if data == expected:
            if phase == 7:
                result = 1
                used = 1
                phase = 0
            else:
                phase = phase + 1
        else:
            phase = 0
    return result


@hw_func
def save_request(rx: uint1_t, ready: uint1_t) -> uint1_t:
    byte = _rx(rx)
    return accept_byte(byte.data, byte.valid, ready)
