"""Unregistered automatic-pipelining development fixture; no hardware access."""
from pypeline import *
import fpgatool_board.basys3.part35t
import fpgatool_board.basys3.leds as leds


@hw_func
def mix(x: uint32_t) -> uint32_t:
    a: uint32_t = x + 0x9e3779b9
    b: uint32_t = (a ^ uint32_t(a >> 16)) + x
    c: uint32_t = (b ^ uint32_t(b << 13)) + a
    return (c ^ uint32_t(c >> 9)) + b


pipeline = AUTO_PIPELINE(mix, start_latency=0, max_latency=6)


@MAIN(100.0)
def development_auto():
    count: Reg[uint32_t] = 0
    value = pipeline(count)
    leds.LD0 = value[7]
    leds.LD1 = 0
    leds.LD2 = 0
    leds.LD3 = 0
    leds.LD4 = 0
    leds.LD5 = 0
    leds.LD6 = 0
    leds.LD7 = 0
    leds.LD8 = 0
    leds.LD9 = 0
    leds.LD10 = 0
    leds.LD11 = 0
    leds.LD12 = 0
    leds.LD13 = 0
    leds.LD14 = 0
    leds.LD15 = 0
    count = count + 1
