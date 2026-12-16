# pyright: reportInvalidTypeForm=none
from pypeline import *
from hardware.mouse_video_1080p import make_mouse_video
PART("xc7a35tcpg236-1")
enable: Input[uint1_t]
ps2_clk: Input[uint1_t]
ps2_data: Input[uint1_t]
x: Input[uint12_t]
y: Input[uint12_t]
active: Input[uint1_t]
r: Input[uint4_t]
g: Input[uint4_t]
b: Input[uint4_t]
hs: Input[uint1_t]
vs: Input[uint1_t]
out_r: Output[uint4_t]
out_g: Output[uint4_t]
out_b: Output[uint4_t]
out_hs: Output[uint1_t]
out_vs: Output[uint1_t]
clk_release: Output[uint1_t]
data_release: Output[uint1_t]
overlay = make_mouse_video()

@MAIN(148.5)
def run():
    px = overlay(enable, ps2_clk, ps2_data, x, y, active, r, g, b, hs, vs)
    out_r = px.r
    out_g = px.g
    out_b = px.b
    out_hs = px.hs
    out_vs = px.vs
    clk_release = px.clk_release
    data_release = px.data_release
