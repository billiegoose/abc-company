"""Isolated elaboration entry: no board imports or shared hardware state."""
from pypeline import *
from component import registered_inverter

PART("xc7a35tcpg236-1")
data_in: Input[uint1_t]
data_out: Output[uint1_t]


@MAIN(100.0)
def run():
    data_out = registered_inverter(data_in)
