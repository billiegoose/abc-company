"""Board-independent registered inverter with an explicit capture and launch."""
from pypeline import *


@hw_func
def registered_inverter(value: uint1_t) -> uint1_t:
    sampled: Reg[uint1_t] = 0
    launched: Reg[uint1_t] = 0
    result: uint1_t = launched
    launched = ~sampled
    sampled = value
    return result
