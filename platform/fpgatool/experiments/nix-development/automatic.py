"""Unregistered automatic-pipelining development fixture; no hardware access."""
from pypeline import *
import fpgatool_board.basys3.part35t
import fpgatool_board.basys3.leds as leds


@hw_func
def mix(x: uint32_t, y: uint32_t) -> uint8_t:
    a: uint32_t = x + y
    b: uint32_t = (a ^ uint32_t(a >> 16)) + y
    c: uint32_t = (b ^ uint32_t(b << 13)) + a
    d: uint32_t = (c ^ uint32_t(c >> 9)) + b
    e: uint32_t = (d ^ uint32_t(d << 15)) + c
    f: uint32_t = (e ^ uint32_t(e >> 11)) + d
    return f[7:0] ^ f[15:8] ^ f[23:16] ^ f[31:24]


pipeline = AUTO_PIPELINE(mix, start_latency=0, max_latency=6)


@MAIN(100.0)
def development_auto():
    count: Reg[uint32_t] = 0
    salt: Reg[uint32_t] = 0x243f6a88
    result: Reg[uint8_t] = 0
    leds.LD0 = result[0]
    leds.LD1 = result[1]
    leds.LD2 = result[2]
    leds.LD3 = result[3]
    leds.LD4 = result[4]
    leds.LD5 = result[5]
    leds.LD6 = result[6]
    leds.LD7 = result[7]
    leds.LD8 = 0
    leds.LD9 = 0
    leds.LD10 = 0
    leds.LD11 = 0
    leds.LD12 = 0
    leds.LD13 = 0
    leds.LD14 = 0
    leds.LD15 = 0
    result = pipeline(count, salt)
    count = count + 0x9e3779b9
    salt = salt + 0x6a09e667
