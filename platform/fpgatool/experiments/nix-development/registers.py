"""Unregistered explicit-register development fixture; no hardware access."""
from pypeline import *
import fpgatool_board.basys3.part35t
import fpgatool_board.basys3.leds as leds


@MAIN(100.0)
def development_registers():
    count: Reg[uint24_t] = 0
    leds.LD0 = count[23]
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
