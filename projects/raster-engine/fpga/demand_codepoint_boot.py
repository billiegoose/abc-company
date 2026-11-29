# pyright: reportInvalidTypeForm=none
"""Qualify the production byte-banked Unicode memory before frame admission."""
from pypeline import *
from ram import make_ram
from fpga.demand_loader import demand_load_t


@struct
class codepoint_boot_t(NamedTuple):
    data: uint24_t
    valid: uint1_t
    ready: uint1_t
    error: uint1_t


def make_codepoint_flash_boot(words):
    words = tuple(words)
    if len(words) > 4095 or any(not 0 <= w <= 0x10ffff or 0xd800 <= w <= 0xdfff for w in words):
        raise ValueError('invalid codepoint reference')
    count = len(words)
    reference, _ = make_ram(uint24_t,4096,ports=('r',),read_latency=1,init=words)
    b0, _ = make_ram(uint8_t,4096,ports=('w','r'),read_latency=1)
    b1, _ = make_ram(uint8_t,4096,ports=('w','r'),read_latency=1)
    b2, _ = make_ram(uint8_t,4096,ports=('w','r'),read_latency=1)

    @hw_func
    def boot(assets: demand_load_t, read_address: uint12_t, read_enable: uint1_t) -> codepoint_boot_t:
        phase: Reg[uint2_t] = 0
        written: Reg[uint13_t] = 0
        cursor: Reg[uint13_t] = 0
        retired: Reg[uint13_t] = 0
        pending: Reg[uint1_t] = 0
        state: uint2_t = phase
        n: uint13_t = written
        index: uint13_t = cursor
        checked: uint13_t = retired
        expected_valid: uint1_t = pending
        loading: uint1_t = state == 0
        checking: uint1_t = state == 1
        ready: uint1_t = state == 2
        ordered: uint1_t = (n < count) & (uint13_t(assets.index) == n)
        scalar: uint1_t = (assets.data <= 0x10ffff) & (~((assets.data >= 0xd800) & (assets.data <= 0xdfff)))
        write: uint1_t = loading & assets.codepoint_write & ordered & scalar & (~assets.ready) & (~assets.error)
        issue: uint1_t = checking & (index < 4096)
        expected = reference(reference.p0_in_t(addr=uint12_t(index),valid=issue))
        pending = issue
        if issue:
            cursor = index + 1
        address: uint12_t = read_address
        read: uint1_t = ready & read_enable
        if checking:
            address = uint12_t(index)
            read = issue
        a = b0(b0.p0_in_t(addr=assets.index,wr_data=uint8_t(assets.data),wr_en=write,valid=write),
            b0.p1_in_t(addr=address,valid=read))
        b = b1(b1.p0_in_t(addr=assets.index,wr_data=uint8_t(assets.data >> 8),wr_en=write,valid=write),
            b1.p1_in_t(addr=address,valid=read))
        c = b2(b2.p0_in_t(addr=assets.index,wr_data=uint8_t(assets.data >> 16),wr_en=write,valid=write),
            b2.p1_in_t(addr=address,valid=read))
        data: uint24_t = uint24_t(a.p1.rd_data) | (uint24_t(b.p1.rd_data) << 8) | (uint24_t(c.p1.rd_data) << 16)
        valid: uint1_t = a.p1.valid & b.p1.valid & c.p1.valid
        if write:
            written = n + 1
        if loading & assets.ready:
            if (n == count) & (assets.codepoint_count == count) & (~assets.codepoint_write):
                phase = 1
            else:
                phase = 3
        if checking:
            if (expected.p0.valid != expected_valid) | (a.p1.valid != expected_valid) | (b.p1.valid != expected_valid) | (c.p1.valid != expected_valid):
                phase = 3
            elif expected_valid:
                if (expected.p0.addr != uint12_t(checked)) | (a.p1.addr != uint12_t(checked)) | (b.p1.addr != uint12_t(checked)) | (c.p1.addr != uint12_t(checked)) | (data != expected.p0.rd_data):
                    phase = 3
                elif checked == 4095:
                    phase = 2
                else:
                    retired = checked + 1
        if assets.error | (assets.codepoint_write & (~write)):
            phase = 3
        return codepoint_boot_t(data=data,valid=valid & ready,ready=ready,error=state == 3)
    return boot
