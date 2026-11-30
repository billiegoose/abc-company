# pyright: reportInvalidTypeForm=none
"""One-time curve table initialization, independent of flash and scene loading."""
from pypeline import *
from ram import make_ram
from fpga.demand_loader import demand_load_t, uint72_t
from fpga.demand_curve_layout import RDC1_CURVES, RDC2_CURVES


def make_curve_boot(words, *, layout=RDC1_CURVES):
    if layout not in (RDC1_CURVES, RDC2_CURVES):
        raise ValueError('unsupported curve layout')
    depth = layout.words
    addr_t = make_uint_t((depth-1).bit_length())
    count_t = make_uint_t(depth.bit_length())
    delta_t = make_uint_t(layout.delta_bits)
    words = tuple(words)
    if len(words) > depth or any(not 0 <= w <= layout.max_left_step for w in words):
        raise ValueError('invalid curve table')
    words = words + (0,) * (depth-len(words))
    source, _ = make_ram(delta_t,depth,ports=('r',),read_latency=1,init=words)

    @hw_func
    def boot() -> demand_load_t:
        cursor: Reg[count_t] = 0
        complete: Reg[uint1_t] = 0
        index: count_t = cursor
        ready: uint1_t = complete
        issue: uint1_t = index < depth
        response = source(source.p0_in_t(addr=addr_t(index),valid=issue))
        result: demand_load_t = demand_load_t(ready=ready,error=0,
            palette_write=0,edge_write=0,text_write=0,codepoint_write=0,
            index=uint12_t(response.p0.addr),data=uint72_t(response.p0.rd_data),
            edge_count=0,text_count=0,codepoint_count=0,font_layout=0,
            curve_write=response.p0.valid & (~ready))
        if issue:
            cursor = index + 1
        if response.p0.valid & (response.p0.addr == depth-1):
            complete = 1
        # READY follows the final write edge, never accompanies it.
        return result
    return boot
