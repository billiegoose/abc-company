# pyright: reportInvalidTypeForm=none
from pypeline import *
from hardware.video_1080p import make_video_generator
from hardware.vga_test_bars import make_vga_test_bars
from vga.timing import VGA_1920_1080
PART("xc7a35tcpg236-1")
enable: Input[uint1_t]
x: Output[uint12_t]
y: Output[uint12_t]
active: Output[uint1_t]
r: Output[uint4_t]
g: Output[uint4_t]
b: Output[uint4_t]
hs: Output[uint1_t]
vs: Output[uint1_t]
generator = make_video_generator(make_vga_test_bars(VGA_1920_1080))

@MAIN(148.5)
def run():
    sample = generator(enable)
    x = sample.x
    y = sample.y
    active = sample.active
    r = sample.r
    g = sample.g
    b = sample.b
    hs = sample.hs
    vs = sample.vs
