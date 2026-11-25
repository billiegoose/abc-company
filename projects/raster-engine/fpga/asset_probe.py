# pyright: reportInvalidTypeForm=none
"""Timing probe for both reload clients and the shared service at 170 MHz.

No renderer or asset BRAM is instantiated. Write checksums keep both consumer
paths observable. It omits the existing startup initializer, which the full
application includes. This is a block probe, not an application bitstream.
"""
from pypeline import *
import fpgatool_board.basys3.part35t
import fpgatool_board.basys3.qspi as pins
import fpgatool_board.basys3.leds as leds
import fpgatool_board.basys3.buttons as buttons
from hardware.xilinx7_clock import MmcmStage, make_mmcm_clock
from hardware.file_bus import make_file_arbiter, file_port_t
from fpga.scene_assets import load_shared_font, load_shared_scene

_clock = make_mmcm_clock(100.0, MmcmStage(17, 2, 5))
clock_170: Wire[uint1_t] = make_clock(170.0)
_bus = make_file_arbiter(initialize_flash=False)


@MAIN(100.0)
def asset_probe_clock():
    generated = _clock(0)
    clock_170 = generated.clock


@MAIN(170.0)
def asset_probe():
    font_port: Reg[file_port_t]
    scene_port: Reg[file_port_t]
    counter: Reg[uint18_t] = 0
    cycle_counter: uint18_t = counter
    counter = counter + 1
    blank_start: Reg[uint1_t] = 0
    blank_deadline: Reg[uint1_t] = 0
    cycle_blank: uint1_t = blank_start
    cycle_deadline: uint1_t = blank_deadline
    blank_start = cycle_counter == 0
    blank_deadline = cycle_counter == 262143
    button_meta: Reg[uint1_t] = 0
    button_sync: Reg[uint1_t] = 0
    previous_button: Reg[uint1_t] = 0
    refresh: uint1_t = button_sync & (~previous_button)
    previous_button = button_sync
    button_sync = button_meta
    button_meta = buttons.BTNC
    font = load_shared_font(font_port, cycle_blank, cycle_deadline, refresh, refresh)
    scene = load_shared_scene(scene_port, cycle_blank, refresh, refresh)
    dq: uint4_t = concat(pins.QspiDQ3_I, pins.QspiDQ2_I, pins.QspiDQ1_I, pins.QspiDQ0_I)
    bus = _bus(dq, font.command, scene.command, uint1_t(0))
    font_port = bus.font
    scene_port = bus.scene
    flash = bus.flash
    pins.QspiCSn = pins.drive_clock_and_cs(flash.cclk, flash.cs_n, not flash.busy)
    pins.QspiDQ0_O = flash.dq0
    pins.QspiDQ0_T = flash.dq0_t
    pins.QspiDQ1_O = flash.dq1
    pins.QspiDQ1_T = flash.dq1_t
    pins.QspiDQ2_O = flash.dq2
    pins.QspiDQ2_T = flash.dq2_t
    pins.QspiDQ3_O = flash.dq3
    pins.QspiDQ3_T = flash.dq3_t
    font_sum: Reg[uint32_t] = 0
    scene_sum: Reg[uint32_t] = 0
    if font.font.write_enable:
        font_sum = font_sum + font.font.write_data
    if scene.assets.palette_write | scene.assets.row_write | scene.assets.event_write:
        scene_sum = scene_sum + scene.assets.data
    folded: uint32_t = font_sum ^ scene_sum
    leds.LD0 = font.font.ready
    leds.LD1 = scene.assets.ready
    leds.LD2 = font.font.error | scene.error
    leds.LD3 = bus.busy
    leds.LD4 = folded[0]
    leds.LD5 = folded[1]
    leds.LD6 = folded[2]
    leds.LD7 = folded[3]
    leds.LD8 = folded[4]
    leds.LD9 = folded[5]
    leds.LD10 = folded[6]
    leds.LD11 = folded[7]
    leds.LD12 = folded[8]
    leds.LD13 = folded[9]
    leds.LD14 = folded[10]
    leds.LD15 = folded[11]
