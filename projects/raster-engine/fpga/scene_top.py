# pyright: reportInvalidTypeForm=none
# pyright: reportUndefinedVariable=none
"""Basys 3 named-file RECT/TEXT engine with shared live asset reloads."""
from pypeline import *
from vga.timing import VGA_1920_1080, make_vga_timing
from vga.types import vga_12bpp_t
import fpgatool_board.basys3.part35t
import fpgatool_board.basys3.qspi as board_flash
import fpgatool_board.basys3.buttons as board_buttons
import fpgatool_board.basys3.leds as leds
import fpgatool_board.basys3.uart as board_uart
import hardware.SPI as spi
from hardware.font_v2.loader import font_v2_load_t
from hardware.file_bus import make_file_arbiter, file_port_t
import fpgatool_board.basys3.live_flash as board_live_flash
from hardware.live_flash import live_flash_application_t
from hardware.xilinx7_clock import MmcmStage, make_mmcm_clock, synchronize_clock_lock
from fpga.scene_loader import assets_t
from fpga.font_v2 import FONT_FILENAME, SCENE_FILENAME
from fpga.scene_assets import load_shared_font, load_shared_scene, collect_reload
from fpga.scene_dynamic import make_scene_engine, scene_output_t
from fpga.scene_diagnostics import report_scene
from fpga.scene_live import observe_quiescent, register_status, parked_flash
from fpga.board import write_video

spi._HALF_PERIOD_CYCLES = 15
spi._BYTE_POWERUP_CYCLES = 2_970_000
spi._BYTE_NORMAL_CS_HIGH_CYCLES = 15
spi._BYTE_RECOVERY_CS_HIGH_CYCLES = 30
spi._BYTE_RES_CYCLES = 14_850
_clock = make_mmcm_clock(100.0, MmcmStage(27, 4, 5), MmcmStage(11, 2, 5))
pixel_clock: Wire[uint1_t] = make_clock(148.5)
pixel_locked: AsyncWire[uint1_t]
_timing = make_vga_timing(VGA_1920_1080)
_draw = make_scene_engine()
_file_bus = make_file_arbiter(FONT_FILENAME, SCENE_FILENAME)


@MAIN(100.0)
def scene_clock():
    generated = _clock(0)
    pixel_clock = generated.clock
    pixel_locked = generated.locked
    leds.LD0 = generated.locked


@MAIN(148.5)
def scene_engine():
    locked = synchronize_clock_lock(pixel_locked)
    # Carry each response/tag/handshake across the same block-boundary register.
    # The service's issue guard covers this command/response pipeline latency.
    font_file_port: Reg[file_port_t]
    scene_file_port: Reg[file_port_t]
    previous_busy: Reg[uint1_t] = 1
    button_meta: Reg[uint1_t] = 0
    button_sync: Reg[uint1_t] = 0
    button_previous: Reg[uint1_t] = 0
    pending_reload: Reg[uint1_t] = 0
    if button_sync & (~button_previous):
        pending_reload = 1
    button_previous = button_sync
    button_sync = button_meta
    button_meta = board_buttons.BTNC
    reload: uint1_t = pending_reload & (~previous_busy) & (~board_live_flash.pause)
    if reload:
        pending_reload = 0
    sig = _timing()
    dq: uint4_t = concat(board_flash.QspiDQ3_I, board_flash.QspiDQ2_I,
                         board_flash.QspiDQ1_I, board_flash.QspiDQ0_I)
    refresh: uint1_t = reload | board_live_flash.reload_request
    # Register beam predicates at the client boundary. Otherwise the timing
    # counter's carry/decode joins the reload FSM's wide register enables.
    # Both pulses move one pixel clock into blank; the two-line guard remains.
    blank_start: Reg[uint1_t] = 0
    blank_deadline: Reg[uint1_t] = 0
    cycle_blank: uint1_t = blank_start
    cycle_deadline: uint1_t = blank_deadline
    blank_start = (sig.pos.x == 0) & (sig.pos.y == 1080)
    blank_deadline = (sig.pos.x == 0) & (sig.pos.y == 1123)
    boot = load_shared_font(font_file_port, cycle_blank, cycle_deadline,
        refresh, board_live_flash.clear_error)
    scene = load_shared_scene(scene_file_port, cycle_blank,
                               refresh, board_live_flash.clear_error)
    bus = _file_bus(dq, boot.command, scene.command, board_live_flash.pause)
    font_file_port = bus.font
    scene_file_port = bus.scene
    load = scene.assets
    refresh_status = collect_reload(refresh, boot.done, scene.done)
    busy: uint1_t = refresh_status.busy | bus.busy | boot.busy | scene.busy
    previous_busy = busy
    application_flash = bus.flash
    quiescent = observe_quiescent(application_flash, ~busy, board_live_flash.pause)
    application = register_status(live_flash_application_t(
        ready=boot.font.ready & load.ready, busy=busy, quiescent=quiescent,
        done=refresh_status.done,
        error=(boot.font.error | scene.error) & (~refresh_status.busy)), refresh)
    live = board_live_flash.proxy(parked_flash(), application, dq[1])
    selected = application_flash
    if live.control.granted:
        selected = live.flash
    board_flash.QspiCSn = board_flash.drive_clock_and_cs(selected.cclk, selected.cs_n, not selected.busy)
    board_flash.QspiDQ0_O = selected.dq0
    board_flash.QspiDQ0_T = selected.dq0_t
    board_flash.QspiDQ1_O = selected.dq1
    board_flash.QspiDQ1_T = selected.dq1_t
    board_flash.QspiDQ2_O = selected.dq2
    board_flash.QspiDQ2_T = selected.dq2_t
    board_flash.QspiDQ3_O = selected.dq3
    board_flash.QspiDQ3_T = selected.dq3_t
    render_assets: Reg[assets_t]
    observed_assets: assets_t = render_assets
    render_font: Reg[font_v2_load_t]
    output = _draw(sig, render_assets, locked, render_font)
    render_font = boot.font
    render_assets = load
    px: Reg[vga_12bpp_t]
    write_video(px)
    if locked:
        px = output.scanout.video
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
    leds.LD11 = selected.busy
    leds.LD12 = load.ready & boot.font.ready
    leds.LD13 = load.error | boot.font.error | output.invalid
    leds.LD14 = output.scanout.underrun
    leds.LD15 = output.deadline
    diagnostic_assets: Reg[assets_t]
    diagnostic_state: Reg[scene_output_t]
    board_uart.RsTx = report_scene(diagnostic_assets, diagnostic_state)
    diagnostic_assets = observed_assets
    diagnostic_state = output
