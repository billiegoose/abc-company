# pyright: reportInvalidTypeForm=none
"""RD03 visual lines + prepacked RFV2 -> mixed X execution -> VGA."""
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
from fpga.demand_engine import demand_font_t, make_demand_engine
from fpga.demand_y import y_upload_t
from fpga.loader import load_t
from fpga.board import write_video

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
_engine = make_demand_engine(_image, packed=True)
_timing = make_vga_timing(VGA_1920_1080, v_start=1080)
_font = make_font_v2_rom(_packed.words, packed=True)
_cp0, _ = make_ram(uint8_t, 4096, ports=('r',), read_latency=1, init=tuple(cp & 255 for cp in _image.codepoints))
_cp1, _ = make_ram(uint8_t, 4096, ports=('r',), read_latency=1, init=tuple((cp >> 8) & 255 for cp in _image.codepoints))
_cp2, _ = make_ram(uint8_t, 4096, ports=('r',), read_latency=1, init=tuple(cp >> 16 for cp in _image.codepoints))
EDGE_COUNT = len(_image.edges)
font_request_a: Wire[uint10_t]
font_request_b: Wire[uint10_t]
font_response_a: Wire[uint36_t]
font_response_b: Wire[uint36_t]
text_request: Wire[uint12_t]
text_response: Wire[uint24_t]
font_read_enable: Wire[uint1_t]


@MAIN(148.5)
def demand_font_memory():
    result = _font(_font.p0_in_t(addr=font_request_a, wr_data=0,
        wr_en=0, valid=font_read_enable), _font.p1_in_t(addr=font_request_b, valid=font_read_enable))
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
    config: packed_font_config_t = packed_font_config_t(metadata_base=0, rows_base=ROWS_BASE,
        kerning_base=KERNING_BASE, patterns_base=PATTERNS_BASE,
        direct_map_base=DIRECT_MAP_BASE, direct_first=DIRECT_FIRST,
        fallback_crop_high=FALLBACK_CROP_HIGH, spacing=SPACING)
    font: demand_font_t = demand_font_t(config=config, ready=uint1_t(FONT_MATCH))
    upload: y_upload_t = y_upload_t(enable=0, kind=0, index=0, data=0)
    palette: load_t = load_t(request=0, address=0, ready=1, error=0, run_count=0,
        palette_write=0, row_write=0, run_write=0, index=0, data=0)
    output = _engine(_timing(), uint1_t(1), uint10_t(EDGE_COUNT), upload,
        palette, font, text_response, font_response_a, font_response_b)
    text_request = output.text_address
    font_request_a = output.font_address_a
    font_request_b = output.font_address_b
    font_read_enable = output.font_enable
    px = output.scanout.video
    if (~font.ready) | output.deadline | output.invalid | output.scanout.underrun:
        px = vga_12bpp_t(r=15, g=0, b=15, hs=output.scanout.video.hs, vs=output.scanout.video.vs)
