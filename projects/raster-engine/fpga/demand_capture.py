# pyright: reportInvalidTypeForm=none
"""RD02 raw-node scene + boot-loaded RFV2 -> mixed X execution -> VGA."""
from pathlib import Path
import struct as binary_struct
from pypeline import *
from ram import make_ram
from vga.timing import make_vga_timing, VGA_1920_1080
from vga.types import vga_12bpp_t
import fpgatool_board.basys3.part35t
from hardware.font_v2.memory import make_font_v2_rom
from hardware.font_v2.loader import consume_font_word
from fpga.demand_compile import decode_scene
from fpga.demand_engine import make_demand_engine
from fpga.demand_y import y_upload_t
from fpga.loader import load_t
from fpga.board import write_video

_image = decode_scene(Path(__file__).with_name('demand-scene.bin').read_bytes())
_font_words = binary_struct.unpack('<1064I', Path(__file__).with_name('font.bin').read_bytes())
_engine = make_demand_engine(_image)
_timing = make_vga_timing(VGA_1920_1080, v_start=1080)
_font = make_font_v2_rom()
_cp0, _ = make_ram(uint8_t, 4096, ports=('r',), read_latency=1, init=tuple(cp & 255 for cp in _image.codepoints))
_cp1, _ = make_ram(uint8_t, 4096, ports=('r',), read_latency=1, init=tuple((cp >> 8) & 255 for cp in _image.codepoints))
_cp2, _ = make_ram(uint8_t, 4096, ports=('r',), read_latency=1, init=tuple(cp >> 16 for cp in _image.codepoints))
EDGE_COUNT = len(_image.edges)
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
    a = _cp0(_cp0.p0_in_t(addr=text_request, valid=1))
    b = _cp1(_cp1.p0_in_t(addr=text_request, valid=1))
    c = _cp2(_cp2.p0_in_t(addr=text_request, valid=1))
    text_response = uint24_t(a.p0.rd_data) | (uint24_t(b.p0.rd_data) << 8) | (uint24_t(c.p0.rd_data) << 16)


@MAIN(148.5)
def demand_capture():
    px: Reg[vga_12bpp_t]
    write_video(px)
    index: Reg[uint11_t] = 0
    words: uint32_t[1064] = _font_words
    active: uint1_t = index < 1064
    word: uint32_t = 0
    if active:
        word = words[index]
        index = index + 1
    boot = consume_font_word(word, active, uint1_t(0), uint1_t(0))
    write_enable: Reg[uint1_t] = 0
    write_address: Reg[uint10_t] = 0
    write_data: Reg[uint32_t] = 0
    font_write_enable = write_enable
    font_write_address = write_address
    font_write_data = write_data
    font_read_enable = boot.ready
    write_enable = boot.write_enable
    write_address = boot.write_address
    write_data = boot.write_data
    upload: y_upload_t = y_upload_t(enable=0, kind=0, index=0, data=0)
    palette: load_t = load_t(request=0, address=0, ready=1, error=0, run_count=0,
        palette_write=0, row_write=0, run_write=0, index=0, data=0)
    output = _engine(_timing(), uint1_t(1), uint10_t(EDGE_COUNT), upload,
        palette, boot, text_response, font_response_a, font_response_b)
    text_request = output.text_address
    font_request_a = output.font_address_a
    font_request_b = output.font_address_b
    px = output.scanout.video
    if output.deadline | output.invalid | output.scanout.underrun:
        px = vga_12bpp_t(r=15, g=0, b=15, hs=output.scanout.video.hs, vs=output.scanout.video.vs)
