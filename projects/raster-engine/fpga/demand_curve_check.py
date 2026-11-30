# pyright: reportInvalidTypeForm=none
"""Verify every destination curve word before admitting any raster work."""
from pypeline import *
from ram import make_ram
from fpga.demand_curve_layout import RDC1_CURVES, RDC2_CURVES


@struct
class curve_check_t(NamedTuple):
    read: uint1_t
    address: uint10_t
    ready: uint1_t
    error: uint1_t


@struct
class curve_check_v2_t(NamedTuple):
    read: uint1_t
    address: uint12_t
    ready: uint1_t
    error: uint1_t


def make_curve_check(words, *, layout=RDC1_CURVES):
    if layout not in (RDC1_CURVES, RDC2_CURVES):
        raise ValueError('unsupported curve layout')
    depth = layout.words
    addr_t = make_uint_t((depth-1).bit_length())
    count_t = make_uint_t(depth.bit_length())
    delta_t = make_uint_t(layout.delta_bits)
    result_t = curve_check_v2_t if layout == RDC2_CURVES else curve_check_t
    words = tuple(words)
    if len(words) > depth or any(not 0 <= w <= layout.max_left_step for w in words):
        raise ValueError('invalid curve reference')
    words = words + (0,) * (depth-len(words))
    reference, _ = make_ram(delta_t,depth,ports=('r',),read_latency=1,init=words)

    @hw_func
    def check(start: uint1_t, valid: uint1_t, address: addr_t,
              data: delta_t) -> result_t:
        issued: Reg[count_t] = 0
        retired: Reg[count_t] = 0
        pending: Reg[uint1_t] = 0
        failed: Reg[uint1_t] = 0
        completed: Reg[uint1_t] = 0
        cursor: count_t = issued
        count: count_t = retired
        expected_valid: uint1_t = pending
        error: uint1_t = failed
        ready: uint1_t = completed
        issue: uint1_t = start & (~error) & (~ready) & (cursor < depth)
        expected = reference(reference.p0_in_t(addr=addr_t(cursor),valid=issue))
        pending = issue
        if issue:
            issued = cursor + 1
        if start & (~ready) & (~error):
            if (valid != expected_valid) | (expected.p0.valid != expected_valid):
                failed = 1
            elif expected_valid:
                if (address != addr_t(count)) | (expected.p0.addr != address) | (data != expected.p0.rd_data):
                    failed = 1
                else:
                    retired = count + 1
                    if count == depth-1:
                        completed = 1
        return result_t(read=issue,address=addr_t(cursor),ready=ready,error=error)
    return check
