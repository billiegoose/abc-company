# pyright: reportInvalidTypeForm=none
from pypeline import *
from hardware.uart_rx import make_uart_rx

uint80_t = make_uint_t(80)
_rx = make_uart_rx(100.0)


@hw_func
def report(rx: uint1_t, busy: uint1_t, flags: uint8_t, position: uint16_t,
           a: uint8_t, b: uint8_t, c: uint8_t, d: uint8_t, lookahead: uint8_t) -> uint1_t:
    """On ASCII R, snapshot idle reader state and transmit ten bytes, 8-N-1."""
    request = _rx(rx)
    packet: Reg[uint80_t] = 0
    active: Reg[uint1_t] = 0
    index: Reg[uint4_t] = 0
    bit: Reg[uint4_t] = 0
    timer: Reg[uint10_t] = 0
    tx: uint1_t = 1
    if active:
        if bit == 0:
            tx = 0
        elif bit < 9:
            tx = packet[0]
        if timer == 867:
            timer = 0
            if bit >= 1 and bit <= 8:
                packet = packet >> 1
            if bit == 9:
                bit = 0
                if index == 9:
                    active = 0
                else:
                    index = index + 1
            else:
                bit = bit + 1
        else:
            timer = timer + 1
    elif request.valid and request.data == 82 and not busy:
        packet = concat(uint8_t(10), lookahead, d, c, b, a,
                        position[15:8], position[7:0], flags, uint8_t(0x46))
        active = 1
        index = 0
        bit = 0
        timer = 0
    return tx
