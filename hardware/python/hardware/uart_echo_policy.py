# pyright: reportInvalidTypeForm=none
# pyright: reportUndefinedVariable=none
"""Optional echo policy; no serial state machine or board pin dependency."""
from pypeline import *


@hw_func
def uart_echo_policy(received: uint16_t, accepted: uint8_t) -> uint16_t:
    sampled_received: Reg[uint16_t] = 0
    sampled_accepted: Reg[uint8_t] = 0
    request: Reg[uint16_t] = 0
    result: uint16_t = request
    # A request is immutable until the transmitter acknowledges it. The RX
    # mailbox supplies one additional waiting byte; the sender must not lap it.
    if uint8_t(request >> 8) == sampled_accepted:
        if uint8_t(sampled_received >> 8) != sampled_accepted:
            request = sampled_received
    sampled_received = received
    sampled_accepted = accepted
    return result
