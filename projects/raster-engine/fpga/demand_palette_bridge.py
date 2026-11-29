# pyright: reportInvalidTypeForm=none
"""Cold-boot palette qualification using the production dual-clock RAM topology."""
from pypeline import *
from hardware.dual_clock_ram import make_dual_clock_ram
from fpga.demand_palette_boot import palette_boot_writer, palette_check_status_t
from fpga.demand_loader import demand_load_t

_ram, _out = make_dual_clock_ram(uint12_t,64)
_in0 = _ram.p0_in_t
_in1 = _ram.p1_in_t
_out0 = _ram.p0_out_t
_out1 = _ram.p1_out_t

scan_address: Wire[uint6_t]
scan_valid: Wire[uint1_t]
read_address: AsyncWire[uint6_t]
read_valid: AsyncWire[uint1_t]
response_address: AsyncWire[uint6_t]
response_valid: AsyncWire[uint1_t]
response_data: AsyncWire[uint12_t]
written: AsyncWire[uint1_t]
verified: AsyncWire[uint1_t]
verify_error: AsyncWire[uint1_t]


@hw_func
def read_palette(p0: _in0,p1: _in1) -> _out:
    scan_address = p1.addr
    scan_valid = p1.valid
    return _out(p0=_out0(addr=0,wr_data=0,wr_en=0,valid=0),
                p1=_out1(addr=response_address,valid=response_valid,rd_data=response_data))


read_palette.p0_in_t = _in0
read_palette.p1_in_t = _in1


@hw_func
def service_palette(pixel_clock: uint1_t,assets: demand_load_t) -> uint1_t:
    status = palette_boot_writer(assets)
    result = _ram(pixel_clock,
        _in0(addr=status.address,wr_data=status.data,wr_en=status.write,valid=status.write),
        _in1(addr=read_address,valid=read_valid))
    response_address = result.p1.addr
    response_valid = result.p1.valid
    response_data = result.p1.rd_data
    written = status.complete
    return status.error


@hw_func
def select_palette_read(check: palette_check_status_t,rendering: uint1_t):
    address: uint6_t = check.address
    enable: uint1_t = check.read
    if check.ready:
        address = scan_address
        enable = rendering & scan_valid
    read_address = address
    read_valid = enable & (~check.error)
    verified = check.ready
    verify_error = check.error
