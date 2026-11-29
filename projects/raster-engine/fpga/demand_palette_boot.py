# pyright: reportInvalidTypeForm=none
"""One-shot palette population and pixel-domain readback qualification."""
from pypeline import *
from ram import make_ram
from fpga.demand_loader import demand_load_t


@struct
class palette_write_status_t(NamedTuple):
    write: uint1_t
    address: uint6_t
    data: uint12_t
    complete: uint1_t
    error: uint1_t


@hw_func
def palette_boot_writer(assets: demand_load_t) -> palette_write_status_t:
    count: Reg[uint7_t] = 0
    complete: Reg[uint1_t] = 0
    failed: Reg[uint1_t] = 0
    n: uint7_t = count
    done: uint1_t = complete
    error: uint1_t = failed
    write: uint1_t = assets.palette_write & (~done) & (~error) & (~assets.ready) & (~assets.error) & (n < 64) & (assets.index == uint12_t(n)) & (assets.data <= 4095)
    if write:
        count = n + 1
    if assets.ready & (~done) & (~error):
        if (n == 64) & (~assets.palette_write):
            complete = 1
        else:
            failed = 1
    if assets.error | (assets.palette_write & (~write)):
        failed = 1
    return palette_write_status_t(write=write,address=uint6_t(assets.index),data=uint12_t(assets.data),complete=done & (~error),error=error)


@struct
class palette_check_status_t(NamedTuple):
    read: uint1_t
    address: uint6_t
    ready: uint1_t
    error: uint1_t


def make_palette_boot_check(words):
    words = tuple(words)
    if len(words) != 64 or any(not 0 <= w <= 4095 for w in words):
        raise ValueError('expected 64 RGB444 palette entries')
    reference, _ = make_ram(uint12_t,64,ports=('r',),read_latency=1,init=words)

    @hw_func
    def check(start: uint1_t, valid: uint1_t, address: uint6_t,
              data: uint12_t) -> palette_check_status_t:
        issued: Reg[uint7_t] = 0
        retired: Reg[uint7_t] = 0
        pending: Reg[uint1_t] = 0
        completed: Reg[uint1_t] = 0
        failed: Reg[uint1_t] = 0
        cursor: uint7_t = issued
        count: uint7_t = retired
        expected_valid: uint1_t = pending
        ready: uint1_t = completed
        error: uint1_t = failed
        issue: uint1_t = start & (~ready) & (~error) & (cursor < 64)
        expected = reference(reference.p0_in_t(addr=uint6_t(cursor),valid=issue))
        pending = issue
        if issue:
            issued = cursor + 1
        if start & (~ready) & (~error):
            if (valid != expected_valid) | (expected.p0.valid != expected_valid):
                failed = 1
            elif expected_valid:
                if (address != uint6_t(count)) | (expected.p0.addr != address) | (data != expected.p0.rd_data):
                    failed = 1
                elif count == 63:
                    completed = 1
                else:
                    retired = count + 1
        return palette_check_status_t(read=issue,address=uint6_t(cursor),ready=ready & (~error),error=error)
    return check
