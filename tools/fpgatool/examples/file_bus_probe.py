# pyright: reportInvalidTypeForm=none
"""Timing-only shared addressed file bus at 170 MHz (14.5% above the 148.5 MHz requirement).

The normal font loader includes the shared QSPI initializer. This probe isolates
the new lookup/streaming core and omits flash setup and STARTUPE2 clock priming.
"""
from pypeline import *
import fpgatool_board.basys3.part35t
import fpgatool_board.basys3.qspi as board_qspi
import fpgatool_board.basys3.leds as board_leds
from hardware.mini_filesystem import uint128_t
from hardware.file_bus import make_file_arbiter, file_command_t, file_port_t, FILESYSTEM, OPEN, READ
from hardware.xilinx7_clock import MmcmStage, make_mmcm_clock, synchronize_clock_lock

_clock = make_mmcm_clock(100.0, MmcmStage(17, 2, 5))
clock_170: Wire[uint1_t] = make_clock(170.0)
clock_locked: AsyncWire[uint1_t]
_bus = make_file_arbiter(initialize_flash=False)
font_port: Wire[file_port_t]
scene_port: Wire[file_port_t]


@MAIN(100.0)
def file_probe_clock():
    clocks = _clock(0)
    clock_170 = clocks.clock
    clock_locked = clocks.locked


@hw_func
def probe_request(port: file_port_t, enabled: uint1_t) -> file_command_t:
    phase: Reg[uint3_t] = 0
    cycle: uint3_t = phase
    if cycle == 0:
        if enabled:
            phase = 1
    elif cycle == 1:
        if port.ready:
            phase = 2
    elif cycle == 2:
        if not port.file.busy:
            phase = 3
            if port.file.error:
                phase = 5
    elif cycle == 3:
        if port.ready:
            phase = 4
    elif cycle == 4:
        if not port.file.busy:
            phase = 5
    elif cycle == 5:
        phase = 6
    operation: uint2_t = READ
    if cycle == 1:
        operation = OPEN
    return file_command_t(valid=port.granted & ((cycle == 1) | (cycle == 3)),
        destination=FILESYSTEM, operation=operation, offset=0, length=1,
        claim=(cycle > 0) & (cycle < 6), release=uint1_t(cycle == 5))


@MAIN(170.0)
def file_bus_probe():
    locked = synchronize_clock_lock(clock_locked)
    font = probe_request(font_port, locked)
    scene = probe_request(scene_port, locked)
    dq: uint4_t = concat(board_qspi.QspiDQ3_I, board_qspi.QspiDQ2_I,
                         board_qspi.QspiDQ1_I, board_qspi.QspiDQ0_I)
    bus = _bus(dq, font, scene, uint1_t(0))
    font_port = bus.font
    scene_port = bus.scene
    flash = bus.flash
    board_qspi.QspiCSn = board_qspi.drive_clock_and_cs(flash.cclk, flash.cs_n, not flash.busy)
    board_qspi.QspiDQ0_O = flash.dq0
    board_qspi.QspiDQ0_T = flash.dq0_t
    board_qspi.QspiDQ1_O = flash.dq1
    board_qspi.QspiDQ1_T = flash.dq1_t
    board_qspi.QspiDQ2_O = flash.dq2
    board_qspi.QspiDQ2_T = flash.dq2_t
    board_qspi.QspiDQ3_O = flash.dq3
    board_qspi.QspiDQ3_T = flash.dq3_t
    folded: uint128_t = bus.font.digest ^ bus.scene.digest
    digest: uint16_t = 0
    for i in range(8):
        digest = digest ^ uint16_t(folded >> (i*16))
    board_leds.LD0 = bus.font.file.opened
    board_leds.LD1 = bus.scene.file.opened
    board_leds.LD2 = bus.busy
    board_leds.LD3 = bus.font.file.error | bus.scene.file.error
    board_leds.LD4 = digest[0]
    board_leds.LD5 = digest[1]
    board_leds.LD6 = digest[2]
    board_leds.LD7 = digest[3]
    board_leds.LD8 = digest[4]
    board_leds.LD9 = digest[5]
    board_leds.LD10 = digest[6]
    board_leds.LD11 = digest[7]
    board_leds.LD12 = digest[8]
    board_leds.LD13 = digest[9]
    board_leds.LD14 = digest[10]
    board_leds.LD15 = digest[11]
