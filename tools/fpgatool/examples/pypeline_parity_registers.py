# pyright: reportInvalidTypeForm=none
from pypeline import *
import fpgatool_board.basys3.part35t
from hardware.pypeline_parity import drive_indicators


@MAIN(100.0)
def parity_registers():
    source: Reg[uint8_t] = 0
    result: Reg[uint8_t] = 0
    drive_indicators(result, 0, 0, 0, 0, 0, 0)
    result = (source ^ 0x5a) + 7
    source = source + 1
