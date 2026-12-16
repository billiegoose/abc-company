# pyright: reportInvalidTypeForm=none
"""RD03 visual lines + prepacked RFV2 -> mixed X execution -> VGA."""
import json
from pathlib import Path
from pypeline import *
from ram import make_ram
from vga.timing import make_vga_timing, VGA_1920_1080
from vga.types import vga_12bpp_t
import fpgatool_board.basys3.part35t
from hardware.font_v2.memory import make_font_v2_rom
from fpga.font_v2 import FontImage
from fpga.demand_layout import font_layout_signature
from fpga.demand_font36_image import pack_font
from hardware.font_v2.types import packed_font_config_t
from fpga.demand_compile import decode_scene
from fpga.board import write_video
from firmware.fpga.demand_fixed_banks import make_fixed_producer
from fpga.demand_curve_layout import RDC1_CURVES, RDC2_CURVES
from fpga.demand_curve_boot import make_curve_boot
from fpga.demand_descriptor_boot import make_descriptor_source, make_descriptor_flash_source
from fpga.demand_loader import demand_load_t
from fpga.demand_codepoint_boot import make_codepoint_flash_boot
from firmware.fpga.demand_row_handoff import make_row_writer, row_request_t
from firmware.fpga.moving_scanout import make_moving_scanout
import fpga.moving_packet_memory as packets
from hardware.ram_ownership import synchronize_bit
from hardware.xilinx7_clock import synchronize_clock_lock

_image = decode_scene(Path(__file__).with_name('demand-scene.bin').read_bytes())
_source_font = FontImage(Path(__file__).with_name('font.bin').read_bytes())
_packed = pack_font(_source_font)
ROWS_BASE = _packed.rows_base
KERNING_BASE = _packed.kerning_base
PATTERNS_BASE = _packed.patterns_base
DIRECT_MAP_BASE = _packed.direct_map_base
DIRECT_FIRST = _packed.direct_first
FALLBACK_CROP_HIGH = _packed.fallback_crop_high
SPACING = _packed.spacing
FONT_MATCH = int(not _image.texts or _image.font_layout == font_layout_signature(_source_font))
_fixed_scene = Path(__file__).with_name('fixed-radius-entrants.json')
_fixed_entrants = tuple(json.loads(_fixed_scene.read_text()))
_curve_asset = Path(__file__).with_name('corner-deltas.json')
_curves = json.loads(_curve_asset.read_text()) if _curve_asset.is_file() else None
_boot_write = bool(_curves and _curves.get('boot_write',False))
_curve_layout = RDC2_CURVES if _curves and _curves.get('version',1)==2 else RDC1_CURVES
_verify_boot_curves = _boot_write and _curve_layout == RDC2_CURVES
_flash_write = bool(_curves and _curves.get('flash_write',False))
_descriptor_boot = bool(_curves and _curves.get('boot_descriptors',False))
_descriptor_flash = bool(_curves and _curves.get('flash_descriptors',False))
_codepoint_flash = bool(_curves and _curves.get('flash_codepoints',False))
boot_assets: Wire[demand_load_t]
boot_ready: Wire[uint1_t]
boot_permit: AsyncWire[uint1_t]
curve_verified: Wire[uint1_t]
curve_verify_error: Wire[uint1_t]
descriptor_ready: Wire[uint1_t]
descriptor_error: Wire[uint1_t]
codepoint_ready: Wire[uint1_t]
codepoint_error: Wire[uint1_t]

@hw_func
def read_curve_assets() -> demand_load_t:
    result: demand_load_t = boot_assets
    if uint1_t(int(_flash_write and _curve_layout == RDC2_CURVES)):
        result.palette_write = 0
        result.edge_write = 0
        result.text_write = 0
        result.codepoint_write = 0
    return result


@hw_func
def no_curve_boot() -> demand_load_t:
    return demand_load_t(ready=1,error=0,palette_write=0,edge_write=0,
        text_write=0,codepoint_write=0,index=0,data=0,edge_count=0,
        text_count=0,codepoint_count=0,font_layout=0,curve_write=0)


@hw_func
def report_curve_check(ready: uint1_t, error: uint1_t) -> uint1_t:
    curve_verified = ready
    curve_verify_error = error
    return ready


@hw_func
def report_descriptor_check(ready: uint1_t, error: uint1_t) -> uint1_t:
    descriptor_ready = ready
    descriptor_error = error
    return ready


if _descriptor_flash:
    _boot = no_curve_boot
    _descriptor_source = make_descriptor_flash_source(_image.texts,read_curve_assets,report_descriptor_check)
    _producer = make_fixed_producer(_image,_fixed_entrants,
        tuple(_curves['words']),_curves['max_left_step'],descriptor_source=_descriptor_source)
elif _descriptor_boot:
    _boot = no_curve_boot
    _descriptor_source = make_descriptor_source(_image.texts,report_descriptor_check)
    _producer = make_fixed_producer(_image,_fixed_entrants,
        tuple(_curves['words']),_curves['max_left_step'],descriptor_source=_descriptor_source)
elif _flash_write:
    _boot = no_curve_boot
    _producer = make_fixed_producer(_image,_fixed_entrants,None,
        _curves['max_left_step'],curve_assets_reader=read_curve_assets,
        curve_verify_words=tuple(_curves['words']),curve_check_reporter=report_curve_check,
        curve_layout=_curve_layout)
elif _boot_write:
    _boot = make_curve_boot(_curves['words'],layout=_curve_layout)
    if _verify_boot_curves:
        _producer = make_fixed_producer(_image,_fixed_entrants,None,
            _curves['max_left_step'],curve_assets_reader=read_curve_assets,
            curve_verify_words=tuple(_curves['words']),curve_check_reporter=report_curve_check,
            curve_layout=_curve_layout)
    else:
        _producer = make_fixed_producer(_image,_fixed_entrants,None,
            _curves['max_left_step'],curve_assets_reader=read_curve_assets)
else:
    _boot = no_curve_boot

    if _curves is not None:
        _producer = make_fixed_producer(_image, _fixed_entrants,
            tuple(_curves['words']), _curves['max_left_step'],
            curve_layout=RDC2_CURVES if _curves.get('version',1)==2 else RDC1_CURVES)
    else:
        _producer = make_fixed_producer(_image, _fixed_entrants)
_render = make_row_writer(_image, shared_memory=False, packed=True, producer=_producer)
_scanout = make_moving_scanout(_image.palette,
    packet_readers=(packets.packet_low, packets.packet_mid, packets.packet_high))
_timing = make_vga_timing(VGA_1920_1080, v_start=1080)
_font = make_font_v2_rom(_packed.words, packed=True)
_cp0, _ = make_ram(uint8_t, 4096, ports=('r',), read_latency=1, init=tuple(cp & 255 for cp in _image.codepoints))
_cp1, _ = make_ram(uint8_t, 4096, ports=('r',), read_latency=1, init=tuple((cp >> 8) & 255 for cp in _image.codepoints))
_cp2, _ = make_ram(uint8_t, 4096, ports=('r',), read_latency=1, init=tuple(cp >> 16 for cp in _image.codepoints))
_codepoint_boot = make_codepoint_flash_boot(_image.codepoints) if _codepoint_flash else None
EDGE_COUNT = len(_image.edges)
font_request_a: Wire[uint10_t]
font_request_b: Wire[uint10_t]
font_response_a: Wire[uint36_t]
font_response_b: Wire[uint36_t]
text_request: Wire[uint12_t]
text_response: Wire[uint24_t]
font_read_enable: Wire[uint1_t]


from firmware.fpga.fixed_components_clock import components_clock

renderer_clock: Wire[uint1_t] = make_clock(74.25)
pixel_clock: Wire[uint1_t] = make_clock(148.5)
video_memory_clock: AsyncWire[uint1_t]
pixel_locked: AsyncWire[uint1_t]

@MAIN(100.0)
def board_clocks():
    clocks = components_clock()
    renderer_clock = clocks.renderer
    pixel_clock = clocks.pixel
    video_memory_clock = clocks.pixel
    pixel_locked = clocks.locked


@MAIN(74.25)
def initialize_curves():
    idle_ready: Reg[uint1_t] = 1
    saved_idle_ready: uint1_t = idle_ready
    idle_ready = 1
    assets = demand_load_t(ready=saved_idle_ready,error=0,palette_write=0,
        edge_write=0,text_write=0,codepoint_write=0,index=0,data=0,
        edge_count=0,text_count=0,codepoint_count=0,font_layout=0,curve_write=0)
    boot_assets = assets
    ready: uint1_t = assets.ready
    if uint1_t(int(_flash_write or _verify_boot_curves)):
        ready = assets.ready & curve_verified & (~curve_verify_error)
    if uint1_t(int(_descriptor_boot or _descriptor_flash)):
        ready = ready & descriptor_ready & (~descriptor_error)
    if uint1_t(int(_codepoint_flash)):
        ready = ready & codepoint_ready & (~codepoint_error)
    boot_ready = ready
    boot_permit = ready


@MAIN(74.25)
def demand_font_memory():
    result = _font(_font.p0_in_t(addr=font_request_a, wr_data=0,
        wr_en=0, valid=font_read_enable), _font.p1_in_t(addr=font_request_b, valid=font_read_enable))
    font_response_a = result.p0.rd_data
    font_response_b = result.p1.rd_data


@MAIN(74.25)
def demand_text_memory():
    a = _cp0(_cp0.p0_in_t(addr=text_request, valid=1))
    b = _cp1(_cp1.p0_in_t(addr=text_request, valid=1))
    c = _cp2(_cp2.p0_in_t(addr=text_request, valid=1))
    text_response = uint24_t(a.p0.rd_data) | (uint24_t(b.p0.rd_data) << 8) | (uint24_t(c.p0.rd_data) << 16)


request: AsyncWire[row_request_t]
completed: AsyncWire[uint1_t]
success: AsyncWire[uint1_t]


@MAIN(74.25)
def render_components():
    config: packed_font_config_t = packed_font_config_t(metadata_base=0, rows_base=ROWS_BASE,
        kerning_base=KERNING_BASE, patterns_base=PATTERNS_BASE,
        direct_map_base=DIRECT_MAP_BASE, direct_first=DIRECT_FIRST,
        fallback_crop_high=FALLBACK_CROP_HIGH, spacing=SPACING)
    # The requester holds the row through completion. Allow the payload to
    # settle while the token crosses the two-register synchronizer.
    row_sample: Reg[uint11_t] = 0
    row: uint11_t = row_sample
    row_sample = request.row
    token: uint1_t = synchronize_bit(request.token)
    render = _render(row, token, uint1_t(FONT_MATCH) & boot_ready, uint10_t(EDGE_COUNT), config,
        text_response, font_response_a, font_response_b)
    packets.write_packets(video_memory_clock, render.address, render.packet, render.write)
    text_request = render.text_address
    font_request_a = render.font_address_a
    font_request_b = render.font_address_b
    font_read_enable = render.font_enable
    completed = render.token
    success = render.success


@MAIN(148.5)
def scan_components():
    video: Reg[vga_12bpp_t]
    write_video(video)
    locked: uint1_t = synchronize_clock_lock(pixel_locked)
    ready: uint1_t = synchronize_bit(boot_permit)
    scan = _scanout(_timing(), locked & ready, completed, success)
    request = scan.request
    video = scan.output.video
