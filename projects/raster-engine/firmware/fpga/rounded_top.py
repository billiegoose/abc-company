# pyright: reportInvalidTypeForm=none
"""Basys 3 version-selected rounded scene player with the shipped packed RFV2 font."""
from pathlib import Path
from pypeline import *
from ram import make_ram
from vga.timing import make_vga_timing, VGA_1920_1080
from vga.types import vga_12bpp_t
import fpgatool_board.basys3.part35t
import fpgatool_board.basys3.qspi as board_flash
import fpgatool_board.basys3.live_flash as board_live_flash
import fpgatool_board.basys3.seven_segment_display as fault_display
from hardware.fault_reporter import fault_reporter
from fpga.rounded_faults import choose_rounded_fault, pixel_first_fault
from hardware.file_bus import make_file_arbiter, file_command_t, file_port_t
from hardware.font_v2.memory import make_font_v2_rom
from hardware.font_v2.types import packed_font_config_t
from hardware.live_flash import live_flash_application_t
from hardware.ram_ownership import synchronize_bit
from hardware.xilinx7_clock import synchronize_clock_lock
from fpga.board import write_video
from fpga.demand_fixed_banks import make_fixed_producer
from fpga.demand_font36_image import pack_font
from fpga.demand_layout import font_layout_signature
from fpga.demand_loader import demand_load_t
from fpga.demand_row_handoff import make_row_writer, row_request_t
from fpga.fixed_components_clock import components_clock
from fpga.font_v2 import FontImage
from fpga.moving_scene_lease import scene_lease
from fpga.moving_scanout import make_moving_scanout
from fpga.rounded_assets import load_rounded_scene
from fpga.rounded_format import FILENAME
from fpga.demand_curve_layout import RDC1_CURVES, RDC2_CURVES

# Selected at staging time; never inferred from untrusted file contents.
ROUNDED_VERSION = 1
CURVE_LAYOUT = RDC2_CURVES if ROUNDED_VERSION == 2 else RDC1_CURVES
RDC2_MODE = int(ROUNDED_VERSION == 2)
from fpga.scene_live import observe_quiescent, parked_flash, register_status
import fpga.moving_packet_memory as packets
import fpga.moving_palette_memory as palette


_font_source = FontImage(Path(__file__).with_name('font.bin').read_bytes())
_packed = pack_font(_font_source)
FONT_LAYOUT = font_layout_signature(_font_source)
ROWS_BASE, KERNING_BASE, PATTERNS_BASE = _packed.rows_base, _packed.kerning_base, _packed.patterns_base
DIRECT_MAP_BASE, DIRECT_FIRST = _packed.direct_map_base, _packed.direct_first
FALLBACK_CROP_HIGH, SPACING = _packed.fallback_crop_high, _packed.spacing
_font = make_font_v2_rom(_packed.words, packed=True)
_cp0, _ = make_ram(uint8_t, 4096, ports=('w','r'), read_latency=1)
_cp1, _ = make_ram(uint8_t, 4096, ports=('w','r'), read_latency=1)
_cp2, _ = make_ram(uint8_t, 4096, ports=('w','r'), read_latency=1)
_bus = make_file_arbiter(scene_name=FILENAME)
_timing = make_vga_timing(VGA_1920_1080, v_start=1080)
_scanout = make_moving_scanout(packet_readers=(packets.packet_low, packets.packet_mid, packets.packet_high),
    palette_reader=palette.read_palette)

renderer_clock: Wire[uint1_t] = make_clock(74.25)
pixel_clock: Wire[uint1_t] = make_clock(148.5)
video_memory_clock: AsyncWire[uint1_t]
pixel_locked: AsyncWire[uint1_t]
request: AsyncWire[row_request_t]
completed: AsyncWire[uint1_t]
success: AsyncWire[uint1_t]
render_permit: AsyncWire[uint1_t]
pixel_ack: AsyncWire[uint1_t]
published: AsyncWire[uint1_t]
pixel_fault: AsyncWire[uint1_t]
pixel_deadline_first: AsyncWire[uint1_t]
pixel_fifo_first: AsyncWire[uint1_t]
palette_read: AsyncWire[uint1_t]
render_enable: Wire[uint1_t]
scene_asset_data: Wire[demand_load_t]
font_request_a: Wire[uint10_t]
font_request_b: Wire[uint10_t]
font_response_a: Wire[uint36_t]
font_response_b: Wire[uint36_t]
font_read_enable: Wire[uint1_t]
text_request: Wire[uint12_t]
text_response: Wire[uint24_t]
render_fault: Wire[uint1_t]
render_fault_code: Wire[uint16_t]


@hw_func
def read_assets() -> demand_load_t:
    return scene_asset_data


_producer = make_fixed_producer(None, None, left_step=CURVE_LAYOUT.max_left_step,
    assets_reader=read_assets, curve_layout=CURVE_LAYOUT)
_render = make_row_writer(packed=True, producer=_producer)


@MAIN(100.0)
def board_clocks():
    clocks = components_clock()
    renderer_clock = clocks.renderer
    pixel_clock = clocks.pixel
    video_memory_clock = clocks.pixel
    pixel_locked = clocks.locked


@MAIN(74.25)
def service_scene():
    file_port: Reg[file_port_t]
    assets: Reg[demand_load_t]
    retire: Reg[uint1_t] = 0
    lease = scene_lease(assets.ready, uint32_t(0), pixel_ack)
    scene = load_rounded_scene(file_port, board_live_flash.reload_request,
        board_live_flash.clear_error, ~lease.held, uint32_t(FONT_LAYOUT), uint1_t(RDC2_MODE))
    bus = _bus(concat(board_flash.QspiDQ3_I, board_flash.QspiDQ2_I,
                     board_flash.QspiDQ1_I, board_flash.QspiDQ0_I),
        file_command_t(valid=0, destination=0, operation=0, offset=0, length=0, claim=0, release=0),
        scene.command, board_live_flash.pause)
    file_port = bus.scene
    assets = scene.assets
    scene_asset_data = assets
    render_permit = lease.permit
    render_enable = lease.held
    palette.service_moving_palette(video_memory_clock, ~lease.held, palette_read,
        uint6_t(assets.index), uint12_t(assets.data), assets.palette_write)

    visible: uint1_t = synchronize_bit(published)
    fault: uint1_t = synchronize_bit(pixel_fault)
    error: uint1_t = scene.error | fault | render_fault
    # A missing scene at power-on is an ordinary condition; only a loader
    # rejection during an explicitly requested reload is a display event.
    reload_seen: Reg[uint1_t] = 0
    if board_live_flash.reload_request:
        reload_seen = 1
    deadline_first: uint1_t = synchronize_bit(pixel_deadline_first)
    fifo_first: uint1_t = synchronize_bit(pixel_fifo_first)
    code: uint16_t = choose_rounded_fault(scene.error & scene.done & reload_seen,
        render_fault_code, deadline_first, fifo_first)
    display_pins = fault_reporter(code != 0, code)
    fault_display.drive_mask(~display_pins.segments, uint1_t(0), ~display_pins.anodes)
    awaiting_frame: uint1_t = assets.ready & (~visible) & (~error)
    busy: uint1_t = scene.busy | bus.busy | awaiting_frame
    done: uint1_t = retire & (~busy)
    if scene.done:
        retire = 1
    if done:
        retire = 0
    application = register_status(live_flash_application_t(ready=visible, busy=busy,
        quiescent=observe_quiescent(bus.flash, ~busy, board_live_flash.pause),
        done=done, error=error), board_live_flash.reload_request)
    live = board_live_flash.proxy(parked_flash(), application, board_flash.QspiDQ1_I)
    pins = bus.flash
    if live.control.granted:
        pins = live.flash
    board_flash.QspiCSn = board_flash.drive_clock_and_cs(pins.cclk, pins.cs_n, ~pins.busy)
    board_flash.QspiDQ0_O = pins.dq0
    board_flash.QspiDQ0_T = pins.dq0_t
    board_flash.QspiDQ1_O = pins.dq1
    board_flash.QspiDQ1_T = pins.dq1_t
    board_flash.QspiDQ2_O = pins.dq2
    board_flash.QspiDQ2_T = pins.dq2_t
    board_flash.QspiDQ3_O = pins.dq3
    board_flash.QspiDQ3_T = pins.dq3_t


@MAIN(74.25)
def read_font():
    result = _font(_font.p0_in_t(addr=font_request_a, wr_data=0, wr_en=0, valid=font_read_enable),
                   _font.p1_in_t(addr=font_request_b, valid=font_read_enable))
    font_response_a = result.p0.rd_data
    font_response_b = result.p1.rd_data


@MAIN(74.25)
def read_codepoints():
    assets = scene_asset_data
    write: uint1_t = assets.codepoint_write & (~render_enable)
    a = _cp0(_cp0.p0_in_t(addr=assets.index, wr_data=uint8_t(assets.data), wr_en=write, valid=write),
        _cp0.p1_in_t(addr=text_request, valid=render_enable))
    b = _cp1(_cp1.p0_in_t(addr=assets.index, wr_data=uint8_t(assets.data >> 8), wr_en=write, valid=write),
        _cp1.p1_in_t(addr=text_request, valid=render_enable))
    c = _cp2(_cp2.p0_in_t(addr=assets.index, wr_data=uint8_t(assets.data >> 16), wr_en=write, valid=write),
        _cp2.p1_in_t(addr=text_request, valid=render_enable))
    text_response = uint24_t(a.p1.rd_data) | (uint24_t(b.p1.rd_data) << 8) | (uint24_t(c.p1.rd_data) << 16)


@MAIN(74.25)
def render_components():
    config: packed_font_config_t = packed_font_config_t(metadata_base=0, rows_base=ROWS_BASE,
        kerning_base=KERNING_BASE, patterns_base=PATTERNS_BASE,
        direct_map_base=DIRECT_MAP_BASE, direct_first=DIRECT_FIRST,
        fallback_crop_high=FALLBACK_CROP_HIGH, spacing=SPACING)
    row_sample: Reg[uint11_t] = 0
    row: uint11_t = row_sample
    row_sample = request.row
    token: uint1_t = synchronize_bit(request.token)
    render = _render(row, token, render_enable, scene_asset_data.edge_count,
        config, text_response, font_response_a, font_response_b)
    packets.write_packets(video_memory_clock, render.address, render.packet, render.write)
    text_request = render.text_address
    font_request_a = render.font_address_a
    font_request_b = render.font_address_b
    font_read_enable = render.font_enable
    completed = render.token
    success = render.success
    render_fault = render.invalid
    render_fault_code = render.fault_code


@MAIN(148.5)
def scan_components():
    video: Reg[vga_12bpp_t]
    write_video(video)
    locked: uint1_t = synchronize_clock_lock(pixel_locked)
    scan = _scanout(_timing(), locked & render_permit, completed, success)
    request = scan.request
    pixel_ack = scan.lease_ack
    published = scan.enabled
    first = pixel_first_fault(scan.deadline, scan.output.underrun)
    pixel_deadline_first = first.deadline
    pixel_fifo_first = first.fifo
    pixel_fault = first.deadline | first.fifo
    palette_read = scan.rendering
    video = scan.output.video
