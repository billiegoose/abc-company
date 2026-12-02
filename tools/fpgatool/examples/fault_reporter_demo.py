# pyright: reportInvalidTypeForm=none
# pyright: reportUndefinedVariable=none
"""Basys 3 demo: set SW15..SW0, then press BTNC to capture that hex code.

Hold the switches steady while pressing. Try a different code and press again:
the first code stays on the display until the FPGA is reconfigured.
"""

from pypeline import *
import fpgatool_board.basys3.part35t
import fpgatool_board.basys3.buttons as buttons
import fpgatool_board.basys3.seven_segment_display as display
import fpgatool_board.basys3.switches as switches
from hardware.buttons import make_button
from hardware.fault_reporter import fault_reporter
from hardware.ram_ownership import synchronize_bit


_button = make_button()


@MAIN(100.0)
def fault_reporter_demo():
    write_enable: Reg[uint1_t] = 0
    pins = fault_reporter(write_enable, concat(
        synchronize_bit(switches.SW15), synchronize_bit(switches.SW14),
        synchronize_bit(switches.SW13), synchronize_bit(switches.SW12),
        synchronize_bit(switches.SW11), synchronize_bit(switches.SW10),
        synchronize_bit(switches.SW9), synchronize_bit(switches.SW8),
        synchronize_bit(switches.SW7), synchronize_bit(switches.SW6),
        synchronize_bit(switches.SW5), synchronize_bit(switches.SW4),
        synchronize_bit(switches.SW3), synchronize_bit(switches.SW2),
        synchronize_bit(switches.SW1), synchronize_bit(switches.SW0),
    ))
    button = _button(buttons.BTNC)
    write_enable = button.pressed

    display.drive_mask(~pins.segments, uint1_t(0), ~pins.anodes)
