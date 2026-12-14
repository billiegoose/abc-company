# pyright: reportInvalidTypeForm=none
# pyright: reportUndefinedVariable=none
"""Minimal Basys 3 ANANA machine: flash mount and first-fault display."""
from pypeline import *
import fpgatool_board.basys3.part35t
import fpgatool_board.basys3.qspi as board_flash
import fpgatool_board.basys3.seven_segment_display as board_display
from hardware.anana_core import make_anana_core

_core = make_anana_core()


@MAIN(100.0)
def anana_core():
    core = _core(concat(board_flash.QspiDQ3_I, board_flash.QspiDQ2_I,
                        board_flash.QspiDQ1_I, board_flash.QspiDQ0_I),
                 uint1_t(0), uint16_t(0),
                 uint1_t(0), uint1_t(0), uint2_t(0),
                 uint24_t(0), uint13_t(0))
    pins = core.flash
    board_flash.QspiCSn = board_flash.drive_clock_and_cs(pins.cclk, pins.cs_n, ~pins.busy)
    board_flash.QspiDQ0_O = pins.dq0
    board_flash.QspiDQ0_T = pins.dq0_t
    board_flash.QspiDQ1_O = pins.dq1
    board_flash.QspiDQ1_T = pins.dq1_t
    board_flash.QspiDQ2_O = pins.dq2
    board_flash.QspiDQ2_T = pins.dq2_t
    board_flash.QspiDQ3_O = pins.dq3
    board_flash.QspiDQ3_T = pins.dq3_t
    board_display.drive_mask(~core.display.segments, uint1_t(0), ~core.display.anodes)
