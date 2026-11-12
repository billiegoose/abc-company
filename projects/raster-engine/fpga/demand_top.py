# pyright: reportInvalidTypeForm=none
# pyright: reportUndefinedVariable=none
"""Basys 3 demand-driven mixed X programs with one shared RFV2 renderer."""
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
from fpga.font_v2 import FONT_FILENAME
from fpga.demand_compile import FILENAME as SCENE_FILENAME
from fpga.scene_assets import load_shared_font, collect_reload
from fpga.demand_assets import load_shared_demand
from fpga.demand_loader import demand_load_t
from fpga.demand_y import y_upload_t
from fpga.loader import load_t
from hardware.font_v2.memory import make_font_v2_rom
from ram import make_ram
from fpga.demand_engine import make_demand_engine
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
_draw = make_demand_engine()
_font = make_font_v2_rom()
_cp0, _ = make_ram(uint8_t, 4096, ports=('w', 'r'), read_latency=1)
_cp1, _ = make_ram(uint8_t, 4096, ports=('w', 'r'), read_latency=1)
_cp2, _ = make_ram(uint8_t, 4096, ports=('w', 'r'), read_latency=1)
font_request_a: Wire[uint10_t]
font_request_b: Wire[uint10_t]
font_response_a: Wire[uint32_t]
font_response_b: Wire[uint32_t]
text_request: Wire[uint12_t]
text_response: Wire[uint24_t]
font_write_enable: Wire[uint1_t]
font_write_address: Wire[uint10_t]
font_write_data: Wire[uint32_t]
font_read_enable: Wire[uint1_t]
text_write_enable: Wire[uint1_t]
text_write_address: Wire[uint12_t]
text_write_data: Wire[uint24_t]
text_read_enable: Wire[uint1_t]
_file_bus = make_file_arbiter(FONT_FILENAME, SCENE_FILENAME)


@MAIN(100.0)
def demand_clock():
    generated = _clock(0)
    pixel_clock = generated.clock
    pixel_locked = generated.locked
    leds.LD0 = generated.locked


@MAIN(148.5)
def demand_engine():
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
    scene = load_shared_demand(scene_file_port, cycle_blank,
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
    render_assets: Reg[demand_load_t]
    assets: demand_load_t = render_assets
    render_font: Reg[font_v2_load_t]
    font: font_v2_load_t = render_font
    upload = y_upload_t(enable=assets.edge_write | assets.text_write,
        kind=assets.text_write, index=uint9_t(assets.index), data=assets.data)
    palette = load_t(request=0, address=0, ready=assets.ready, error=assets.error,
        run_count=0, palette_write=assets.palette_write, row_write=0, run_write=0,
        index=uint16_t(assets.index), data=uint18_t(assets.data))
    output = _draw(sig, locked & assets.ready & (~assets.error), assets.edge_count,
        upload, palette, font, text_response, font_response_a, font_response_b)
    font_request_a = output.font_address_a
    font_request_b = output.font_address_b
    text_request = output.text_address
    font_write_enable = font.write_enable
    font_write_address = font.write_address
    font_write_data = font.write_data
    font_read_enable = font.ready
    text_write_enable = assets.codepoint_write
    text_write_address = assets.index
    text_write_data = uint24_t(assets.data)
    text_read_enable = assets.ready & font.ready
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
    # Ready/fault indicators remain available on LD12..LD15. The legacy RYD2
    # counters describe RY04 glyph events and do not describe RD01 packets.
    board_uart.RsTx = 1


@MAIN(148.5)
def demand_font_memory():
    address: uint10_t = font_request_a
    if font_write_enable:
        address = font_write_address
    result = _font(_font.p0_in_t(addr=address, wr_data=font_write_data,
        wr_en=font_write_enable, valid=font_read_enable | font_write_enable),
        _font.p1_in_t(addr=font_request_b, valid=font_read_enable))
    font_response_a = result.p0.rd_data
    font_response_b = result.p1.rd_data


@MAIN(148.5)
def demand_text_memory():
    a = _cp0(_cp0.p0_in_t(addr=text_write_address, wr_data=uint8_t(text_write_data), wr_en=text_write_enable, valid=1),
        _cp0.p1_in_t(addr=text_request, valid=text_read_enable))
    b = _cp1(_cp1.p0_in_t(addr=text_write_address, wr_data=uint8_t(text_write_data >> 8), wr_en=text_write_enable, valid=1),
        _cp1.p1_in_t(addr=text_request, valid=text_read_enable))
    c = _cp2(_cp2.p0_in_t(addr=text_write_address, wr_data=uint8_t(text_write_data >> 16), wr_en=text_write_enable, valid=1),
        _cp2.p1_in_t(addr=text_request, valid=text_read_enable))
    text_response = uint24_t(a.p1.rd_data) | (uint24_t(b.p1.rd_data) << 8) | (uint24_t(c.p1.rd_data) << 16)
