# pyright: reportInvalidTypeForm=none
"""Shared pin interface for the Basys 3 parity fixtures."""

from pypeline import *
import fpgatool_board.basys3.leds as leds
import fpgatool_board.basys3.seven_segment as display


@hw_func
def drive_indicators(value: uint8_t, reference: uint1_t, stages: uint3_t,
                     fixed: uint1_t, area: uint1_t, delay: uint1_t, fsm: uint1_t):
    leds.LD0 = value[0]
    leds.LD1 = value[1]
    leds.LD2 = value[2]
    leds.LD3 = value[3]
    leds.LD4 = value[4]
    leds.LD5 = value[5]
    leds.LD6 = value[6]
    leds.LD7 = value[7]
    leds.LD8 = reference
    leds.LD9 = stages[0]
    leds.LD10 = stages[1]
    leds.LD11 = stages[2]
    leds.LD12 = fixed
    leds.LD13 = area
    leds.LD14 = delay
    leds.LD15 = fsm

    display.AN0 = 1
    display.AN1 = 1
    display.AN2 = 1
    display.AN3 = 1
    display.CA = 1
    display.CB = 1
    display.CC = 1
    display.CD = 1
    display.CE = 1
    display.CF = 1
    display.CG = 1
    display.DP = 1
