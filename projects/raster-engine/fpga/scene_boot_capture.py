# pyright: reportInvalidTypeForm=none
"""Empty memories -> hardware RY04 loader -> Y compositor -> X interpreter."""
from pathlib import Path
from pypeline import *
from ram import make_ram
from vga.timing import make_vga_timing, VGA_1920_1080
from vga.types import vga_12bpp_t
import fpgatool_board.basys3.part35t
from fpga.font_v2 import SCENE_FLASH_BASE as FLASH_BASE
from hardware.font_v2.loader import consume_font_word, font_v2_load_t
import struct
from fpga.scene_loader import load_scene, assets_t
from fpga.scene_dynamic import make_scene_engine
from fpga.board import write_video

_binary = Path(__file__).with_name('scene.bin').read_bytes()
_bytes, _ = make_ram(uint8_t, 1 << (len(_binary)-1).bit_length(), ports=('r',), read_latency=1, init=tuple(_binary))
_font_words = struct.unpack('<1064I', Path(__file__).with_name('font.bin').read_bytes())
_font_bytes, _ = make_ram(uint32_t, 2048, ports=('r',), read_latency=1, init=_font_words)
_draw = make_scene_engine()
_sig = make_vga_timing(VGA_1920_1080, v_start=1080)


@MAIN(148.5)
def scene_boot_capture():
    previous_ready: Reg[uint1_t] = 1
    previous_done: Reg[uint1_t] = 0
    previous_data: Reg[uint8_t] = 0
    load = load_scene(previous_ready, previous_done, previous_data, 0)
    data = _bytes(_bytes.p0_in_t(addr=load.address-FLASH_BASE, valid=load.request))
    previous_ready = (~load.request) & (~data.p0.valid)
    previous_done = data.p0.valid
    previous_data = data.p0.rd_data
    font_index: Reg[uint11_t] = 0
    font_word = _font_bytes(_font_bytes.p0_in_t(addr=font_index, valid=font_index < 1064))
    if font_index < 1064:
        font_index = font_index + 1
    font = consume_font_word(font_word.p0.rd_data, font_word.p0.valid, uint1_t(0), uint1_t(0))
    render_font: Reg[font_v2_load_t]
    render_assets: Reg[assets_t]
    result = _draw(_sig(), render_assets, uint1_t(1), render_font)
    render_font = font
    render_assets = load
    px: Reg[vga_12bpp_t]
    write_video(px)
    px = result.scanout.video
    if result.deadline | result.invalid | result.scanout.underrun | load.error | font.error:
        px = vga_12bpp_t(r=15, g=0, b=15, hs=result.scanout.video.hs, vs=result.scanout.video.vs)
