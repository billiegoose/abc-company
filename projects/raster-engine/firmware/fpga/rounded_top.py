# pyright: reportInvalidTypeForm=none
"""Basys 3 version-selected rounded scene player with the shipped packed RFV2 font."""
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
from hardware.font_v2.repack import repack_result_t
from fpga.scene_assets import load_shared_font
from fpga.font_ram_commit import commit_font_ram, font_commit_t, font_ram_response_t
from hardware.live_flash import live_flash_application_t
from hardware.ram_ownership import synchronize_bit
from hardware.xilinx7_clock import synchronize_clock_lock
from fpga.board import write_video
from firmware.fpga.demand_fixed_banks import make_fixed_producer
from fpga.demand_loader import demand_load_t
from firmware.fpga.demand_row_handoff import make_row_writer, row_request_t
from firmware.fpga.fixed_components_clock import components_clock
from fpga.moving_scene_lease import scene_lease
from firmware.fpga.moving_scanout import make_moving_scanout
from fpga.staged_rounded_assets import load_staged_rounded_scene
from fpga.rounded_format import FILENAME
from fpga.demand_curve_layout import RDC1_CURVES, RDC2_CURVES

# Selected at staging time; never inferred from untrusted file contents.
ROUNDED_VERSION = 2
CURVE_LAYOUT = RDC2_CURVES if ROUNDED_VERSION == 2 else RDC1_CURVES
RDC2_MODE = int(ROUNDED_VERSION == 2)
from fpga.scene_live import observe_quiescent, parked_flash, register_status
import fpga.moving_packet_memory as packets
import fpga.moving_palette_memory as palette


_font = make_font_v2_rom(packed=True)
_font_stage = make_font_v2_rom(packed=True)
_cp0, _ = make_ram(uint8_t, 4096, ports=('w','r'), read_latency=1)
_cp1, _ = make_ram(uint8_t, 4096, ports=('w','r'), read_latency=1)
_cp2, _ = make_ram(uint8_t, 4096, ports=('w','r'), read_latency=1)
_bus = make_file_arbiter(scene_name=FILENAME)
_timing = make_vga_timing(VGA_1920_1080, v_start=1080)
_scanout = make_moving_scanout(packet_readers=(packets.packet_low, packets.packet_mid, packets.packet_high),
    palette_reader=palette.read_palette, admission_end=1120)

renderer_clock: Wire[uint1_t] = make_clock(74.25)
pixel_clock: Wire[uint1_t] = make_clock(148.5)
video_memory_clock: AsyncWire[uint1_t]
pixel_locked: AsyncWire[uint1_t]
request: AsyncWire[row_request_t]
completed: AsyncWire[uint1_t]
success: AsyncWire[uint1_t]
render_permit: AsyncWire[uint1_t]
pixel_ack: AsyncWire[uint1_t]
retire_window: AsyncWire[uint1_t]
copy_window: AsyncWire[uint1_t]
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
font_config: Wire[packed_font_config_t]
font_raw_write: Wire[uint1_t]
font_raw_address: Wire[uint10_t]
font_raw_data: Wire[uint32_t]
font_conversion: Wire[repack_result_t]
font_repack_response: Wire[uint36_t]
font_commit: Wire[font_commit_t]
font_stage_response: Wire[font_ram_response_t]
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
    font_port: Reg[file_port_t]
    font_dirty: Reg[uint1_t] = 1
    font_copy_granted: Reg[uint1_t] = 0
    font_commit_busy: Reg[uint1_t] = 0
    raw_write: Reg[uint1_t] = 0
    raw_address: Reg[uint10_t] = 0
    raw_data: Reg[uint32_t] = 0
    assets: Reg[demand_load_t]
    retire: Reg[uint1_t] = 0
    boot = load_shared_font(font_port, uint1_t(1), uint1_t(0),
        board_live_flash.reload_request & (~font_commit_busy), board_live_flash.clear_error,
        uint1_t(1), uint1_t(1), font_repack_response)
    retire_safe: uint1_t = synchronize_bit(retire_window)
    copy_safe: uint1_t = synchronize_bit(copy_window)
    submit: uint1_t = boot.done & boot.font.ready & (~boot.font.error) & font_dirty
    active = commit_font_ram(submit, boot.packed_config, boot.font_layout,
        font_stage_response, retire_safe, font_copy_granted, board_live_flash.clear_error)
    font_commit = active
    font_commit_busy = active.busy | submit
    font_config = active.config
    if active.published:
        font_dirty = 0
    if boot.font.write_enable | boot.packing.write_enable:
        font_dirty = 1
    font_conversion = boot.packing
    font_raw_write = raw_write
    font_raw_address = raw_address
    font_raw_data = raw_data
    raw_write = boot.font.write_enable
    raw_address = boot.font.write_address
    raw_data = boot.font.write_data
    compatible: uint1_t = (assets.text_count == 0) | (assets.font_layout == active.layout)
    lease = scene_lease(assets.ready & active.ready & compatible & (~active.retiring), uint32_t(0), pixel_ack)
    font_copy_granted = (~lease.held) & copy_safe
    scene = load_staged_rounded_scene(file_port, board_live_flash.reload_request,
        board_live_flash.clear_error, (~lease.held) & copy_safe, active.layout, retire_safe)
    font_busy: uint1_t = boot.busy | active.busy | submit
    scene_command: file_command_t = scene.command
    # Cold boot must publish the font layout before permitting scene ingestion.
    # Once an active font exists, either asset may stage concurrently.
    if (~active.ready) & font_busy:
        scene_command = file_command_t(valid=0, destination=0, operation=0, offset=0, length=0, claim=0, release=0)
    bus = _bus(concat(board_flash.QspiDQ3_I, board_flash.QspiDQ2_I,
                     board_flash.QspiDQ1_I, board_flash.QspiDQ0_I),
        boot.command,
        scene_command, board_live_flash.pause)
    file_port = bus.scene
    font_port = bus.font
    assets = scene.assets
    scene_asset_data = assets
    render_permit = lease.permit
    render_enable = lease.held
    palette.service_moving_palette(video_memory_clock, ~lease.held, palette_read,
        uint6_t(assets.index), uint12_t(assets.data), assets.palette_write)

    visible: uint1_t = synchronize_bit(published)
    fault: uint1_t = synchronize_bit(pixel_fault)
    error: uint1_t = boot.font.error | active.error | scene.error | fault | render_fault
    # A missing scene at power-on is an ordinary condition; only a loader
    # rejection during an explicitly requested reload is a display event.
    reload_seen: Reg[uint1_t] = 0
    if board_live_flash.reload_request:
        reload_seen = 1
    deadline_first: uint1_t = synchronize_bit(pixel_deadline_first)
    fifo_first: uint1_t = synchronize_bit(pixel_fifo_first)
    code: uint16_t = choose_rounded_fault((scene.error & scene.done & reload_seen) | ((boot.font.error & boot.done | active.error) & reload_seen),
        render_fault_code, deadline_first, fifo_first)
    display_pins = fault_reporter(code != 0, code)
    fault_display.drive_mask(~display_pins.segments, uint1_t(0), ~display_pins.anodes)
    awaiting_frame: uint1_t = assets.ready & active.ready & compatible & (~visible) & (~error)
    busy: uint1_t = font_busy | scene.busy | bus.busy | awaiting_frame
    done: uint1_t = retire & (~busy)
    if scene.done | boot.done | active.published:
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
    commit = font_commit
    a: uint10_t = font_request_a
    if commit.write:
        a = commit.write_address
    reading: uint1_t = font_read_enable & render_enable
    result = _font(_font.p0_in_t(addr=a, wr_data=commit.write_data, wr_en=commit.write, valid=commit.write | reading),
                   _font.p1_in_t(addr=font_request_b, valid=reading))
    font_response_a = result.p0.rd_data
    font_response_b = result.p1.rd_data


@MAIN(74.25)
def stage_font():
    convert = font_conversion
    commit = font_commit
    address: uint10_t = convert.write_address
    data: uint36_t = convert.write_data
    writing: uint1_t = font_raw_write | convert.write_enable
    if font_raw_write:
        address = font_raw_address
        data = uint36_t(font_raw_data)
    read_address: uint10_t = convert.read_address
    if commit.read:
        read_address = commit.read_address
    result = _font_stage(_font_stage.p0_in_t(addr=address, wr_data=data, wr_en=writing, valid=writing),
        _font_stage.p1_in_t(addr=read_address, valid=convert.read_enable | commit.read))
    replay_valid: Reg[uint1_t] = 0
    font_repack_response = result.p1.rd_data
    font_stage_response = font_ram_response_t(valid=replay_valid & result.p1.valid,
        address=result.p1.addr, data=result.p1.rd_data)
    replay_valid = commit.read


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
    config: packed_font_config_t = font_config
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
    beam = _timing()
    # Withdraw permission well before the final visible row's handoff.
    # A late candidate waits another frame. Actual writes still require
    # the acknowledged exclusive lease AND the early vertical blank window.
    retire_window = (beam.pos.y == 1079) & (beam.pos.x < 1024)
    copy_window = (beam.pos.y >= 1080) & (beam.pos.y < 1082)
    scan = _scanout(beam, locked & render_permit, completed, success)
    request = scan.request
    pixel_ack = scan.lease_ack
    published = scan.enabled
    first = pixel_first_fault(scan.deadline, scan.output.underrun)
    pixel_deadline_first = first.deadline
    pixel_fifo_first = first.fifo
    pixel_fault = first.deadline | first.fifo
    palette_read = scan.rendering
    video = scan.output.video
