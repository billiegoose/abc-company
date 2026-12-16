# pyright: reportInvalidTypeForm=none
"""Board-independent 1080p video functions with explicit pixel boundaries."""
from pypeline import *
from vga.timing import VGA_1920_1080, make_vga_timing
from vga.types import vga_12bpp_t, vga_timing_signals_t, vga_pos_t


@struct
class video_sample_t(NamedTuple):
    x: uint12_t
    y: uint12_t
    active: uint1_t
    r: uint4_t
    g: uint4_t
    b: uint4_t
    hs: uint1_t
    vs: uint1_t


def make_video_generator(draw):
    timing = make_vga_timing(VGA_1920_1080)

    @hw_func
    def generate(enable: uint1_t) -> video_sample_t:
        sample: Reg[video_sample_t]
        result: video_sample_t = sample
        if enable:
            sig = timing()
            px = draw(sig)
            sample = video_sample_t(x=sig.pos.x, y=sig.pos.y, active=sig.active,
                                    r=px.r, g=px.g, b=px.b, hs=px.hs, vs=px.vs)
        return result

    return generate


@hw_func
def black(sig: vga_timing_signals_t) -> vga_12bpp_t:
    return vga_12bpp_t(r=0, g=0, b=0, hs=sig.hsync, vs=sig.vsync)
