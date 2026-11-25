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
from fpga.demand_engine import demand_font_t, make_demand_engine
from fpga.scene_live import observe_quiescent, register_status, parked_flash
from fpga.board import write_video

from hardware.ram_ownership import (make_ram_ownership, select_memory_clock,
                                   synchronize_bit)
import fpga.demand_memory as memory

_clock = make_mmcm_clock(100.0, MmcmStage(27, 4, 5), MmcmStage(11, 2, 5))
# Give CPU write paths 7.5 ns from launch to the RAM edge, with 2.5 ns
# from that edge to the next launch. Check both against the routed delays.
_computer_memory_clock = make_mmcm_clock(100.0, MmcmStage(10, 1, 10, output_phase=270))
_ownership = make_ram_ownership()
pixel_clock: Wire[uint1_t] = make_clock(148.5)
ram_display_clock: Wire[uint1_t]
ram_computer_clock: Wire[uint1_t]
ram_computer_locked: AsyncWire[uint1_t]
pixel_locked: AsyncWire[uint1_t]
_timing = make_vga_timing(VGA_1920_1080)
_draw = make_demand_engine(shared_memory=True, packed=True)
_file_bus = make_file_arbiter(FONT_FILENAME, SCENE_FILENAME)
font_request_a: AsyncWire[uint10_t]
font_request_b: AsyncWire[uint10_t]
font_response_a: AsyncWire[uint36_t]
font_response_b: AsyncWire[uint36_t]
text_request: AsyncWire[uint12_t]
text_response: AsyncWire[uint24_t]
gpu_memory_enable: AsyncWire[uint1_t]
gpu_font_enable: AsyncWire[uint1_t]
gpu_grant: AsyncWire[uint1_t]
gpu_release_request: AsyncWire[uint1_t]
gpu_release_ack: AsyncWire[uint1_t]
gpu_published: AsyncWire[uint1_t]
blank_epoch: AsyncWire[uint1_t]
shared_font: AsyncWire[demand_font_t]
shared_scene: AsyncWire[demand_load_t]
shared_error: AsyncWire[uint1_t]
ownership_fault: AsyncWire[uint1_t]


@MAIN(100.0)
def demand_clock():
    generated = _clock(0)
    pixel_clock = generated.clock
    ram_display_clock = generated.clock
    pixel_locked = generated.locked
    computer_memory = _computer_memory_clock(0)
    ram_computer_clock = computer_memory.clock
    ram_computer_locked = computer_memory.locked
    leds.LD0 = generated.locked


@MAIN(100.0)
def demand_flash():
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
    computer_lease: Reg[uint1_t] = 1
    computer_ack: Reg[uint1_t] = 0
    quiet: Reg[uint2_t] = 0
    old_quiet: uint2_t = quiet
    owner = _ownership(~computer_lease, computer_ack, gpu_release_ack, pixel_locked, ram_computer_locked)
    gpu_grant = owner.display_grant
    gpu_release_request = owner.display_release
    ownership_fault = owner.fault
    seen_blank: Reg[uint1_t] = 0
    synchronized_blank: uint1_t = synchronize_bit(blank_epoch)
    cycle_blank: uint1_t = synchronized_blank != seen_blank
    seen_blank = synchronized_blank
    dq: uint4_t = concat(board_flash.QspiDQ3_I, board_flash.QspiDQ2_I,
                         board_flash.QspiDQ1_I, board_flash.QspiDQ0_I)
    refresh: uint1_t = reload | board_live_flash.reload_request
    # Port B returns the previous owner-clock read to the in-place converter.
    repack_data: Feedback[uint36_t]
    boot = load_shared_font(font_file_port, cycle_blank, uint1_t(0), refresh,
        board_live_flash.clear_error, owner.computer_grant, uint1_t(1), repack_data)
    scene = load_shared_demand(scene_file_port, cycle_blank, refresh,
        board_live_flash.clear_error, owner.computer_grant)
    bus = _file_bus(dq, boot.command, scene.command, board_live_flash.pause)
    font_file_port = bus.font
    scene_file_port = bus.scene
    render_assets: Reg[demand_load_t]
    assets: demand_load_t = render_assets
    render_font: Reg[font_v2_load_t]
    font: font_v2_load_t = render_font
    shared_font = demand_font_t(config=boot.packed_config, ready=boot.font.ready)
    shared_scene = assets
    writing: uint1_t = font.write_enable | boot.packing.write_enable | assets.palette_write | assets.edge_write | assets.text_write | assets.codepoint_write
    if writing:
        quiet = 0
    else:
        if quiet < 3:
            quiet = quiet + 1
        if old_quiet >= 2:
            computer_ack = owner.computer_release
    incompatible: uint1_t = boot.font.ready & scene.assets.ready & (scene.assets.text_count != 0) & (
        scene.assets.font_layout != boot.font_layout)
    if (~boot.font.ready) | (~scene.assets.ready) | incompatible:
        computer_lease = 1
    elif (~boot.busy) & (~scene.busy):
        computer_lease = 0
    selected_clock: uint1_t = select_memory_clock(ram_computer_clock, ram_display_clock, owner.select_display)
    ports = memory.service(selected_clock, owner.select_display,
        owner.computer_grant, owner.display_grant, font, assets,
        font_request_a, font_request_b, text_request, gpu_memory_enable, boot.packing, gpu_font_enable)
    font_response_a = ports.font_a
    font_response_b = ports.font_b
    repack_data = ports.font_b
    text_response = ports.codepoints
    render_font = boot.font
    render_assets = scene.assets
    published: uint1_t = synchronize_bit(gpu_published)
    refresh_status = collect_reload(refresh, boot.done, scene.done)
    error: uint1_t = boot.font.error | scene.error | owner.fault | incompatible
    shared_error = error
    awaiting_publication: uint1_t = boot.font.ready & scene.assets.ready & (~published) & (~error)
    busy: uint1_t = refresh_status.busy | bus.busy | boot.busy | scene.busy | owner.busy | awaiting_publication
    previous_busy = busy
    pending_done: Reg[uint1_t] = 0
    cycle_done: uint1_t = pending_done & (~busy)
    if refresh_status.done:
        pending_done = 1
    if cycle_done:
        pending_done = 0
    application_flash = bus.flash
    quiescent = observe_quiescent(application_flash, ~busy, board_live_flash.pause)
    application = register_status(live_flash_application_t(
        ready=published, busy=busy, quiescent=quiescent, done=cycle_done,
        error=error & (~refresh_status.busy)), refresh)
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
    leds.LD11 = selected.busy


@MAIN(148.5)
def demand_engine():
    locked = synchronize_clock_lock(pixel_locked)
    grant: uint1_t = synchronize_bit(gpu_grant)
    release: uint1_t = synchronize_bit(gpu_release_request)
    fatal: uint1_t = synchronize_bit(ownership_fault)
    error: uint1_t = synchronize_bit(shared_error)
    sig = _timing()
    epoch: Reg[uint1_t] = 0
    blank_epoch = epoch
    blank_start: Reg[uint1_t] = 0
    safe_blank: Reg[uint1_t] = 0
    old_blank_start: uint1_t = blank_start
    blank: uint1_t = safe_blank
    blank_start = (sig.pos.x == 0) & (sig.pos.y == 1080)
    safe_blank = (sig.pos.y >= 1080) & (sig.pos.y < 1123)
    if old_blank_start:
        epoch = ~epoch
    acknowledgement: Reg[uint1_t] = 0
    stopping: Reg[uint1_t] = 0
    publishing: Reg[uint1_t] = 1
    active: Reg[uint1_t] = 0
    capture: Reg[uint1_t] = 0
    drain_busy: Reg[uint1_t] = 1
    quiet: Reg[uint3_t] = 0
    old_quiet: uint3_t = quiet
    old_active: uint1_t = active
    capture_now: uint1_t = capture
    draining: uint1_t = drain_busy
    font: Reg[demand_font_t]
    assets: Reg[demand_load_t]
    held_font: demand_font_t = font
    held_assets: demand_load_t = assets
    release_pending: uint1_t = release != acknowledgement
    capture = grant & publishing & blank & (~stopping) & (~release_pending)
    if capture:
        publishing = 0
    if capture_now:
        # The computer holds this descriptor from before grant until after
        # release acknowledgement. A registered strobe fans out to its fields.
        font = shared_font
        assets = demand_load_t(ready=shared_scene.ready, error=shared_scene.error,
            palette_write=0, edge_write=0, text_write=0, codepoint_write=0,
            index=0, data=0, edge_count=shared_scene.edge_count,
            text_count=shared_scene.text_count, codepoint_count=shared_scene.codepoint_count)
        active = 1
    if release_pending & blank:
        stopping = 1
        active = 0
    if not grant:
        stopping = 0
        publishing = 1
        active = 0
    enabled: uint1_t = old_active & grant & (~fatal) & locked
    upload: y_upload_t = y_upload_t(enable=0, kind=0, index=0, data=0)
    palette = load_t(request=0, address=0, ready=held_assets.ready & enabled,
        error=held_assets.error, run_count=0, palette_write=0, row_write=0,
        run_write=0, index=0, data=0)
    draw_font = demand_font_t(config=held_font.config, ready=held_font.ready & enabled)
    output = _draw(sig, enabled & held_assets.ready & (~held_assets.error), held_assets.edge_count,
        upload, palette, draw_font, text_response, font_response_a, font_response_b)
    gpu_memory_enable = enabled & held_font.ready
    gpu_font_enable = output.font_enable
    font_request_a = output.font_address_a
    font_request_b = output.font_address_b
    text_request = output.text_address
    gpu_published = enabled & held_assets.ready & held_font.ready
    gpu_release_ack = acknowledgement
    drain_busy = output.busy | memory.edge_enable | memory.text_enable
    if old_active | draining:
        quiet = 0
    else:
        if quiet < 7:
            quiet = quiet + 1
        if stopping & (old_quiet >= 4):
            acknowledgement = release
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
    leds.LD12 = enabled & held_assets.ready & held_font.ready
    leds.LD13 = error | fatal | output.invalid
    leds.LD14 = output.scanout.underrun
    leds.LD15 = output.deadline
    board_uart.RsTx = 1
