# pyright: reportInvalidTypeForm=none
"""Mouse host and cursor overlay share one 148.5 MHz clock, not a bus CDC."""
from pypeline import *
from vga.timing import VGA_1920_1080
from vga.types import vga_pos_t, vga_timing_signals_t, vga_12bpp_t
from hardware.ps2_mouse import make_ps2_mouse
from hardware.mouse_cursor import make_mouse_cursor


@struct
class mouse_video_result_t(NamedTuple):
    r: uint4_t
    g: uint4_t
    b: uint4_t
    hs: uint1_t
    vs: uint1_t
    clk_release: uint1_t
    data_release: uint1_t


def make_mouse_video():
    mouse = make_ps2_mouse(148.5, 1920, 1080)
    cursor = AUTO_PIPELINE(make_mouse_cursor(VGA_1920_1080), latency=2)

    @hw_func
    def overlay(enable: uint1_t, ps2_clk: uint1_t, ps2_data: uint1_t,
                x: uint12_t, y: uint12_t, active: uint1_t,
                r: uint4_t, g: uint4_t, b: uint4_t, hs: uint1_t, vs: uint1_t) -> mouse_video_result_t:
        px: Reg[vga_12bpp_t]
        result: vga_12bpp_t = px
        clk_release: uint1_t = 1
        data_release: uint1_t = 1
        if enable:
            m = mouse(ps2_clk, ps2_data)
            clk_release = m.clk_release
            data_release = m.data_release
            sig = vga_timing_signals_t(pos=vga_pos_t(x=x, y=y), active=active,
                                       hsync=hs, vsync=vs, start_of_frame=0, end_of_frame=0)
            bg = vga_12bpp_t(r=r, g=g, b=b, hs=hs, vs=vs)
            px = cursor(sig, bg, m.x, m.y, m.left, m.middle, m.right, m.wheel, m.wheel_mode)
        return mouse_video_result_t(r=result.r, g=result.g, b=result.b, hs=result.hs, vs=result.vs,
                                    clk_release=clk_release, data_release=data_release)

    return overlay
