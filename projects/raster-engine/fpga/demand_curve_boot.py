# pyright: reportInvalidTypeForm=none
"""One-time curve table initialization, independent of flash and scene loading."""
from pypeline import *
from ram import make_ram
from fpga.demand_loader import demand_load_t, uint72_t


def make_curve_boot(words):
    words = tuple(words)
    if len(words) > 1024 or any(not 0 <= w <= 3 for w in words):
        raise ValueError('invalid two-bit curve table')
    words = words + (0,) * (1024-len(words))
    source, _ = make_ram(uint2_t,1024,ports=('r',),read_latency=1,init=words)

    @hw_func
    def boot() -> demand_load_t:
        cursor: Reg[uint11_t] = 0
        complete: Reg[uint1_t] = 0
        index: uint11_t = cursor
        ready: uint1_t = complete
        issue: uint1_t = index < 1024
        response = source(source.p0_in_t(addr=uint10_t(index),valid=issue))
        result: demand_load_t = demand_load_t(ready=ready,error=0,
            palette_write=0,edge_write=0,text_write=0,codepoint_write=0,
            index=uint12_t(response.p0.addr),data=uint72_t(response.p0.rd_data),
            edge_count=0,text_count=0,codepoint_count=0,font_layout=0,
            curve_write=response.p0.valid & (~ready))
        if issue:
            cursor = index + 1
        if response.p0.valid & (response.p0.addr == 1023):
            complete = 1
        # READY follows the final write edge, never accompanies it.
        return result
    return boot
