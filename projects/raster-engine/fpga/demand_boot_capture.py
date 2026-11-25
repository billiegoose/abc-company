# pyright: reportInvalidTypeForm=none
"""Empty node/text/font memories -> RD03 and RFV2 loaders -> mixed X -> VGA."""
from pathlib import Path
import struct as binary_struct
from pypeline import *
from ram import make_ram
from vga.timing import make_vga_timing, VGA_1920_1080
from vga.types import vga_12bpp_t
import fpgatool_board.basys3.part35t
from hardware.font_v2.memory import make_font_v2_rom
from hardware.font_v2.loader import consume_font_word, font_v2_load_t
from hardware.font_v2.repack import repack_font, repack_result_t, supports_packed_font
from hardware.font_v2.repack import packed_config_fields
from fpga.demand_layout_hw import demand_layout_signature, layout_step_hw
from fpga.demand_loader import consume_scene_byte, demand_load_t
from fpga.demand_compile import decode_scene
from fpga.demand_engine import demand_font_t, make_demand_engine
from fpga.demand_y import y_upload_t
from fpga.loader import load_t
from fpga.board import write_video

_scene_binary = Path(__file__).with_name('demand-scene.bin').read_bytes()
_image = decode_scene(_scene_binary)
SCENE_SIZE = len(_scene_binary)
_scene_rom, _ = make_ram(uint8_t, 1 << (SCENE_SIZE-1).bit_length(),
    ports=('r',), read_latency=1, init=tuple(_scene_binary))
_font_words = binary_struct.unpack('<1064I', Path(__file__).with_name('font.bin').read_bytes())
_font_rom, _ = make_ram(uint32_t, 2048, ports=('r',), read_latency=1, init=_font_words)
_engine = make_demand_engine(packed=True)
_timing = make_vga_timing(VGA_1920_1080, v_start=1080)
_font = make_font_v2_rom(packed=True)
_cp0, _ = make_ram(uint8_t, 4096, ports=('w', 'r'), read_latency=1)
_cp1, _ = make_ram(uint8_t, 4096, ports=('w', 'r'), read_latency=1)
_cp2, _ = make_ram(uint8_t, 4096, ports=('w', 'r'), read_latency=1)
EDGE_COUNT = len(_image.edges)
font_request_a: Wire[uint10_t]
font_request_b: Wire[uint10_t]
font_response_a: Wire[uint36_t]
font_response_b: Wire[uint36_t]
text_request: Wire[uint12_t]
text_response: Wire[uint24_t]
font_write_enable: Wire[uint1_t]
font_write_address: Wire[uint10_t]
font_write_data: Wire[uint32_t]
font_read_enable: Wire[uint1_t]
font_packing: Wire[repack_result_t]
text_write_enable: Wire[uint1_t]
text_write_address: Wire[uint12_t]
text_write_data: Wire[uint24_t]
text_read_enable: Wire[uint1_t]


@MAIN(148.5)
def demand_font_memory():
    packing = font_packing
    address: uint10_t = font_request_a
    word: uint36_t = uint36_t(font_write_data)
    write: uint1_t = font_write_enable | packing.write_enable
    if font_write_enable:
        address = font_write_address
    elif packing.write_enable:
        address = packing.write_address
        word = packing.write_data
    port_b: uint10_t = font_request_b
    if packing.read_enable:
        port_b = packing.read_address
    result = _font(_font.p0_in_t(addr=address, wr_data=word,
        wr_en=write, valid=font_read_enable | write),
        _font.p1_in_t(addr=port_b, valid=font_read_enable | packing.read_enable))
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


@MAIN(148.5)
def demand_boot_capture():
    px: Reg[vga_12bpp_t]
    write_video(px)
    index: Reg[uint11_t] = 0
    active: uint1_t = index < 1064
    words = _font_rom(_font_rom.p0_in_t(addr=index, valid=active))
    if active:
        index = index + 1
    boot = consume_font_word(words.p0.rd_data, words.p0.valid, uint1_t(0), uint1_t(0))
    scene_index: Reg[uint15_t] = 0
    scene_valid: uint1_t = scene_index < SCENE_SIZE
    scene_bytes = _scene_rom(_scene_rom.p0_in_t(addr=scene_index, valid=scene_valid))
    if scene_valid:
        scene_index = scene_index + 1
    parsed = consume_scene_byte(scene_bytes.p0.rd_data, scene_bytes.p0.valid,
        uint1_t(0), uint1_t(0), uint16_t(SCENE_SIZE))
    render_assets: Reg[demand_load_t]
    assets: demand_load_t = render_assets
    render_font: Reg[font_v2_load_t]
    font: font_v2_load_t = render_font
    font_write_enable = font.write_enable
    font_write_address = font.write_address
    font_write_data = font.write_data
    converted: Reg[uint1_t] = 0
    failed: Reg[uint1_t] = 0
    fallback: Reg[uint3_t] = 0
    local_converted: uint1_t = converted
    pack = repack_font(font, font_response_b, font.ready & supports_packed_font(font) & (~local_converted), uint1_t(0))
    font_packing = pack
    if pack.done:
        converted = 1
        fallback = pack.fallback_crop_high
    if pack.error | (font.ready & (~supports_packed_font(font))):
        failed = 1
    metrics = demand_layout_signature(boot, uint1_t(0))
    layout: Reg[uint32_t] = 0
    if pack.done:
        layout = layout_step_hw(layout_step_hw(metrics, uint32_t(font.glyph_count)), uint32_t(font.config.spacing))
    compatible: uint1_t = (assets.text_count == 0) | (assets.font_layout == layout)
    draw_font = demand_font_t(config=packed_config_fields(font.config, fallback), ready=local_converted & compatible)
    text_write_enable = assets.codepoint_write
    text_write_address = assets.index
    text_write_data = uint24_t(assets.data)
    text_read_enable = assets.ready & draw_font.ready
    upload = y_upload_t(enable=assets.edge_write | assets.text_write,
        kind=assets.text_write, index=uint9_t(assets.index), data=assets.data)
    palette = load_t(request=0, address=0, ready=assets.ready, error=assets.error,
        run_count=0, palette_write=assets.palette_write, row_write=0, run_write=0,
        index=uint16_t(assets.index), data=uint18_t(assets.data))
    output = _engine(_timing(), assets.ready & (~assets.error), assets.edge_count,
        upload, palette, draw_font, text_response, font_response_a, font_response_b)
    render_font = boot
    render_assets = parsed
    text_request = output.text_address
    font_request_a = output.font_address_a
    font_request_b = output.font_address_b
    font_read_enable = output.font_enable
    px = output.scanout.video
    if output.deadline | output.invalid | output.scanout.underrun | parsed.error | boot.error | failed | (local_converted & assets.ready & (~compatible)):
        px = vga_12bpp_t(r=15, g=0, b=15, hs=output.scanout.video.hs, vs=output.scanout.video.vs)
