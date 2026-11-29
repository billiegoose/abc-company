# pyright: reportInvalidTypeForm=none
"""Independent dual-clock palette for the moving raster engine.

The CPU owns writes only under a quiescent pixel-domain lease. The read
port is clocked directly by the pixel clock, without an intervening CPU
register. No legacy geometry or text memory wires are imported.
"""
from pypeline import *
from hardware.dual_clock_ram import make_dual_clock_ram

palette_address: AsyncWire[uint6_t]
palette_data: AsyncWire[uint12_t]
_palette, _out = make_dual_clock_ram(uint12_t,64)
_in0 = _palette.p0_in_t
_in1 = _palette.p1_in_t
_out0 = _palette.p0_out_t
_out1 = _palette.p1_out_t


@hw_func
def read_palette(p0: _in0,p1: _in1) -> _out:
    palette_address = p1.addr
    return _out(p0=_out0(addr=0,wr_data=0,wr_en=0,valid=0),
                p1=_out1(addr=0,valid=1,rd_data=palette_data))


read_palette.p0_in_t = _in0
read_palette.p1_in_t = _in1


@hw_func
def service_moving_palette(pixel_clock: uint1_t,write_allowed: uint1_t,
                           read_enable: uint1_t,address: uint6_t,
                           data: uint12_t,write: uint1_t) -> uint1_t:
    # The CPU-domain asset lease already includes acknowledged pixel drain.
    # Never feed a raw pixel-domain level into a CPU RAM write enable.
    accepted: uint1_t = write & write_allowed
    response = _palette(pixel_clock,
        _in0(addr=address,wr_data=data,wr_en=accepted,valid=accepted),
        _in1(addr=palette_address,valid=read_enable))
    palette_data = response.p1.rd_data
    return accepted
