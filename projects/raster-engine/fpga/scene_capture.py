# pyright: reportInvalidTypeForm=none
from pathlib import Path
from pypeline import *
from vga.timing import make_vga_timing, VGA_1920_1080
from vga.types import vga_12bpp_t
import fpgatool_board.basys3.part35t
from fpga.scene_compile import decode_scene
from fpga.scene_loader import assets_t
from fpga.scene_dynamic import make_scene_engine
from fpga.board import write_video

from fpga.font_v2 import load_font
from hardware.font_v2.loader import font_v2_load_t
from hardware.font_v2.types import font_v2_config_t
_font = load_font(Path(__file__).with_name('font.bin'))
_program = decode_scene(Path(__file__).with_name('scene.bin').read_bytes(), _font)
EVENT_COUNT = len(_program[2])
_METADATA_BASE, _CROP_BASE, _ROWS_BASE, _KERNING_BASE, _PATTERNS_BASE = _font.header[5:10]
_SPACING, _PAGE_COUNT = _font.header[14:16]
_PAGE_0_A, _PAGE_0_B = _font.header[24:26]
_PAGE_1_A, _PAGE_1_B = _font.header[26:28]
_PAGE_2_A, _PAGE_2_B = _font.header[28:30]
_PAGE_3_A, _PAGE_3_B = _font.header[30:32]
_PAGE_4_A, _PAGE_4_B = _font.header[32:34]
_PAGE_5_A, _PAGE_5_B = _font.header[34:36]
_PAGE_6_A, _PAGE_6_B = _font.header[36:38]
_PAGE_7_A, _PAGE_7_B = _font.header[38:40]
_draw = make_scene_engine(_program)
_sig = make_vga_timing(VGA_1920_1080, v_start=1080)


@MAIN(148.5)
def scene_capture():
    sig = _sig()
    assets = assets_t(request=0, address=0, ready=sig.pos.x < 2200, error=0, palette_write=0, row_write=0,
                      event_write=0, font_write=0, index=0, part=0, data=0,
                      event_count=EVENT_COUNT, font_count=0, font_index_base=0)
    config: font_v2_config_t = font_v2_config_t(metadata_base=_METADATA_BASE, crop_base=_CROP_BASE,
        rows_base=_ROWS_BASE, kerning_base=_KERNING_BASE, patterns_base=_PATTERNS_BASE,
        spacing=_SPACING, page_count=_PAGE_COUNT,
        pages_a=[_PAGE_0_A, _PAGE_1_A, _PAGE_2_A, _PAGE_3_A, _PAGE_4_A, _PAGE_5_A, _PAGE_6_A, _PAGE_7_A],
        pages_b=[_PAGE_0_B, _PAGE_1_B, _PAGE_2_B, _PAGE_3_B, _PAGE_4_B, _PAGE_5_B, _PAGE_6_B, _PAGE_7_B])
    font: font_v2_load_t = font_v2_load_t(config=config, ready=1, error=0, write_enable=0, write_address=0, write_data=0)
    result = _draw(sig, assets, uint1_t(1), font)
    px: Reg[vga_12bpp_t]
    write_video(px)
    px = result.scanout.video
    if result.deadline | result.invalid | result.scanout.underrun:
        px = vga_12bpp_t(r=15, g=0, b=15, hs=result.scanout.video.hs, vs=result.scanout.video.vs)
