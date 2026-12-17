# pyright: reportInvalidTypeForm=none
# pyright: reportUndefinedVariable=none
"""The world's worst e-reader: four characters of raw QSPI-backed text at a time."""

from pypeline import *
import fpgatool_board.basys3.part35t
import fpgatool_board.basys3.qspi as board_qspi
import fpgatool_board.basys3.buttons as board_buttons
import fpgatool_board.basys3.leds as board_leds
import fpgatool_board.basys3.seven_segment_display as board_seven_segment
import hardware.QSPI as qspi_flash
import hardware.buttons as button_hw
import fpgatool_board.basys3.uart as board_uart
import hardware.flash_read_diagnostics as diagnostics
from hardware.seven_segment_glyphs import ascii_to_segments
from hardware.seven_segment_scan import make_digit_scanner

_button = button_hw.make_button()
_scan_digit = make_digit_scanner(dwell_bits=16, initial_count=1)


_TEXT_ADDRESS = 0x3E0000
# Keep one erased 0xFF byte available as an end-of-text sentinel.
_TEXT_MAX_LENGTH = 65535
_TEXT_LAST_POSITION = _TEXT_MAX_LENGTH - 4

_ST_READY = 0
_ST_WINDOW_READY = 1
_ST_WINDOW_LAUNCH = 2
_ST_WINDOW_WAIT = 3


@struct
class qspi_text_window_t(NamedTuple):
    cclk: uint1_t
    cs_n: uint1_t
    dq0: uint1_t
    dq0_t: uint1_t
    dq1: uint1_t
    dq1_t: uint1_t
    dq2: uint1_t
    dq2_t: uint1_t
    dq3: uint1_t
    dq3_t: uint1_t
    char0: uint8_t
    char1: uint8_t
    char2: uint8_t
    char3: uint8_t
    position: uint16_t
    lookahead: uint8_t
    valid: uint1_t
    busy: uint1_t
    error: uint1_t
    quad_enabled: uint1_t
    quad_activity: uint1_t


@hw_func
def read_text_window(dq: uint4_t, move_left: uint1_t, move_right: uint1_t) -> qspi_text_window_t:
    # Each visible window reads four characters plus one lookahead byte.  An
    # erased 0xFF byte terminates the document, so no header or startup scan is
    # required and a plain text file can be flashed directly with program-data.
    state: Reg[uint2_t] = _ST_WINDOW_READY
    byte_index: Reg[uint3_t] = 0
    position: Reg[uint16_t] = 0
    char0: Reg[uint8_t] = 32
    char1: Reg[uint8_t] = 32
    char2: Reg[uint8_t] = 32
    char3: Reg[uint8_t] = 32
    valid: Reg[uint1_t] = 0
    error: Reg[uint1_t] = 0
    can_move_right: Reg[uint1_t] = 0
    lookahead: Reg[uint8_t] = 255

    op: uint2_t = qspi_flash.FLASH_OP_NONE
    address: uint32_t = uint32_t(_TEXT_ADDRESS)
    if state == _ST_WINDOW_LAUNCH:
        op = qspi_flash.FLASH_OP_READ
        address = uint32_t(_TEXT_ADDRESS) + uint32_t(position) + byte_index

    flash = qspi_flash.flash_byte_io(dq, op, address, uint8_t(0), uint1_t(0), uint1_t(0))

    if state == _ST_READY:
        if move_left and position > 0:
            position = position - 1
            byte_index = 0
            lookahead = 255
            state = _ST_WINDOW_READY
        elif move_right and can_move_right and position < _TEXT_LAST_POSITION:
            position = position + 1
            byte_index = 0
            lookahead = 255
            state = _ST_WINDOW_READY

    elif state == _ST_WINDOW_READY:
        if flash.ready:
            state = _ST_WINDOW_LAUNCH

    elif state == _ST_WINDOW_LAUNCH:
        state = _ST_WINDOW_WAIT

    else:  # _ST_WINDOW_WAIT
        if flash.done:
            if byte_index == 0:
                if flash.read_data == 255:
                    char0 = 32
                    char1 = 32
                    char2 = 32
                    char3 = 32
                    valid = 0
                    error = 1
                    can_move_right = 0
                    state = _ST_READY
                else:
                    char0 = flash.read_data
                    valid = 1
                    error = 0
                    byte_index = 1
                    state = _ST_WINDOW_READY
            elif byte_index == 1:
                if flash.read_data == 255:
                    char1 = 32
                    char2 = 32
                    char3 = 32
                    can_move_right = 0
                    byte_index = 0
                    state = _ST_READY
                else:
                    char1 = flash.read_data
                    byte_index = 2
                    state = _ST_WINDOW_READY
            elif byte_index == 2:
                if flash.read_data == 255:
                    char2 = 32
                    char3 = 32
                    can_move_right = 0
                    byte_index = 0
                    state = _ST_READY
                else:
                    char2 = flash.read_data
                    byte_index = 3
                    state = _ST_WINDOW_READY
            elif byte_index == 3:
                if flash.read_data == 255:
                    char3 = 32
                    can_move_right = 0
                    byte_index = 0
                    state = _ST_READY
                else:
                    char3 = flash.read_data
                    byte_index = 4
                    state = _ST_WINDOW_READY
            else:
                lookahead = flash.read_data
                can_move_right = flash.read_data != 255
                byte_index = 0
                state = _ST_READY

    busy: uint1_t = state != _ST_READY
    return qspi_text_window_t(
        cclk=flash.cclk,
        cs_n=flash.cs_n,
        dq0=flash.dq0,
        dq0_t=flash.dq0_t,
        dq1=flash.dq1,
        dq1_t=flash.dq1_t,
        dq2=flash.dq2,
        dq2_t=flash.dq2_t,
        dq3=flash.dq3,
        dq3_t=flash.dq3_t,
        char0=char0,
        char1=char1,
        char2=char2,
        char3=char3,
        position=position,
        lookahead=lookahead,
        valid=valid,
        busy=busy,
        error=error,
        quad_enabled=flash.quad_enabled,
        quad_activity=flash.quad_activity,
    )


@MAIN(100.0)
def flash_qspi_read():
    left_button = _button(board_buttons.BTNL)
    right_button = _button(board_buttons.BTNR)

    dq: uint4_t = concat(
        board_qspi.QspiDQ3_I, board_qspi.QspiDQ2_I,
        board_qspi.QspiDQ1_I, board_qspi.QspiDQ0_I
    )
    page = read_text_window(dq, left_button.repeat, right_button.repeat)

    board_qspi.QspiCSn = board_qspi.drive_clock_and_cs(page.cclk, page.cs_n, not page.busy)
    board_qspi.QspiDQ0_O = page.dq0
    board_qspi.QspiDQ0_T = page.dq0_t
    board_qspi.QspiDQ1_O = page.dq1
    board_qspi.QspiDQ1_T = page.dq1_t
    board_qspi.QspiDQ2_O = page.dq2
    board_qspi.QspiDQ2_T = page.dq2_t
    board_qspi.QspiDQ3_O = page.dq3
    board_qspi.QspiDQ3_T = page.dq3_t

    flags: uint8_t = uint8_t(page.valid) | (uint8_t(page.error) << 1) | (uint8_t(page.quad_activity) << 3) | (uint8_t(page.quad_enabled) << 4)
    board_uart.RsTx = diagnostics.report(board_uart.RsRx, page.busy, flags, page.position,
                                          page.char0, page.char1, page.char2, page.char3, page.lookahead)

    digit = _scan_digit()
    character: uint8_t = page.char3
    if digit == 1:
        character = page.char2
    elif digit == 2:
        character = page.char1
    elif digit == 3:
        character = page.char0
    board_seven_segment.drive(ascii_to_segments(character), uint1_t(0), digit)

    board_leds.LD0 = 0
    board_leds.LD1 = 0
    board_leds.LD2 = 0
    board_leds.LD3 = 0
    board_leds.LD4 = 0
    board_leds.LD5 = 0
    board_leds.LD6 = 0
    board_leds.LD7 = 0
    board_leds.LD8 = 0
    board_leds.LD9 = 0
    board_leds.LD10 = 0
    board_leds.LD11 = page.busy
    # Hardware proof indicators:
    #   LD15 = the flash Configuration Register reports QUAD enabled.
    #   LD12 = sticky flag set only after a 4-bit QSPI payload nibble was sampled.
    board_leds.LD12 = page.quad_activity
    board_leds.LD13 = page.error
    board_leds.LD14 = page.valid
    board_leds.LD15 = page.quad_enabled
