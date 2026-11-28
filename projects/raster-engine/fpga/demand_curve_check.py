# pyright: reportInvalidTypeForm=none
"""Verify every destination curve word before admitting any raster work."""
from pypeline import *
from ram import make_ram


@struct
class curve_check_t(NamedTuple):
    read: uint1_t
    address: uint10_t
    ready: uint1_t
    error: uint1_t


def make_curve_check(words):
    words = tuple(words)
    if len(words) > 1024 or any(not 0 <= w <= 3 for w in words):
        raise ValueError('invalid curve reference')
    words = words + (0,) * (1024-len(words))
    reference, _ = make_ram(uint2_t,1024,ports=('r',),read_latency=1,init=words)

    @hw_func
    def check(start: uint1_t, valid: uint1_t, address: uint10_t,
              data: uint2_t) -> curve_check_t:
        issued: Reg[uint11_t] = 0
        retired: Reg[uint11_t] = 0
        pending: Reg[uint1_t] = 0
        failed: Reg[uint1_t] = 0
        completed: Reg[uint1_t] = 0
        cursor: uint11_t = issued
        count: uint11_t = retired
        expected_valid: uint1_t = pending
        error: uint1_t = failed
        ready: uint1_t = completed
        issue: uint1_t = start & (~error) & (~ready) & (cursor < 1024)
        expected = reference(reference.p0_in_t(addr=uint10_t(cursor),valid=issue))
        pending = issue
        if issue:
            issued = cursor + 1
        if start & (~ready) & (~error):
            if (valid != expected_valid) | (expected.p0.valid != expected_valid):
                failed = 1
            elif expected_valid:
                if (address != uint10_t(count)) | (expected.p0.addr != address) | (data != expected.p0.rd_data):
                    failed = 1
                else:
                    retired = count + 1
                    if count == 1023:
                        completed = 1
        return curve_check_t(read=issue,address=uint10_t(cursor),ready=ready,error=error)
    return check
