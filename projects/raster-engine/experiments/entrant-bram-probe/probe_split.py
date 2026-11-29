# pyright: reportInvalidTypeForm=none
"""Standalone physical qualification of the entrant's 512x56 single-port RAM."""
from pypeline import *
from fpga.geometry_memory import make_data_ram
from fpga.endpoint_sort import uint56_t
import fpgatool_board.basys3.part35t
import fpgatool_board.basys3.seven_segment_display as display
from hardware.fault_reporter import fault_reporter

_low, _ = make_data_ram(uint32_t,512,ports=('rw',))
_high, _ = make_data_ram(uint24_t,512,ports=('rw',))


@hw_func
def pattern(address: uint9_t, invert: uint1_t) -> uint56_t:
    a: uint56_t = uint56_t(address)
    word: uint56_t = uint56_t(0x02d05202498cbe) ^ a ^ (a << 9) ^ (a << 18) ^ (a << 27) ^ (a << 36) ^ (a << 45) ^ (a << 54)
    if invert:
        word = ~word
    return word


@hw_func
def probe_step() -> uint16_t:
    # Fill, drain, exhaustive readback, then repeat with complemented data.
    phase: Reg[uint3_t] = 0
    cursor: Reg[uint10_t] = 0
    retired: Reg[uint10_t] = 0
    pending: Reg[uint1_t] = 0
    invert: Reg[uint1_t] = 0
    spacing: Reg[uint3_t] = 0
    result: Reg[uint16_t] = 0
    state: uint3_t = phase
    index: uint10_t = cursor
    count: uint10_t = retired
    expected_valid: uint1_t = pending
    code: uint16_t = result
    gap: uint3_t = spacing
    write: uint1_t = (state == 0) & (index < 512) & (gap == 0)
    read: uint1_t = (state == 2) & (index < 512)
    address: uint9_t = uint9_t(index)
    word: uint56_t = pattern(address,invert)
    lo = _low(_low.p0_in_t(addr=address,wr_data=uint32_t(word),wr_en=write,valid=write | read))
    hi = _high(_high.p0_in_t(addr=address,wr_data=uint24_t(word >> 32),wr_en=write,valid=write | read))
    data: uint56_t = uint56_t(lo.p0.rd_data) | (uint56_t(hi.p0.rd_data) << 32)
    pending = read
    if state == 0:
        spacing = gap + 1
        if write:
            cursor = index + 1
            if index == 511:
                phase = 1
    elif state == 1:
        cursor = 0
        retired = 0
        phase = 2
    elif state == 2:
        if read:
            cursor = index + 1
        if (lo.p0.valid != expected_valid) | (hi.p0.valid != expected_valid):
            result = uint16_t(0xc000) | uint16_t(count)
            phase = 4
        elif expected_valid:
            if (lo.p0.addr != uint9_t(count)) | (hi.p0.addr != uint9_t(count)):
                result = uint16_t(0xd000) | uint16_t(count)
                phase = 4
            elif data != pattern(uint9_t(count),invert):
                result = uint16_t(0xb000) | (uint16_t(invert) << 9) | uint16_t(count)
                phase = 4
            elif count == 511:
                if invert:
                    result = 0x600d
                    phase = 3
                else:
                    invert = 1
                    cursor = 0
                    retired = 0
                    spacing = 0
                    phase = 0
            else:
                retired = count + 1
    return code


@MAIN(100.0)
def probe():
    code: uint16_t = probe_step()
    pins = fault_reporter(code != 0,code)
    display.drive_mask(~pins.segments,uint1_t(0),~pins.anodes)
