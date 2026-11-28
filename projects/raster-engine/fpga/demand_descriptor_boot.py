# pyright: reportInvalidTypeForm=none
"""Exercise the existing byte-banked descriptor memory before frame admission."""
from pypeline import *
from ram import make_ram
from fpga.demand_words import make_words72, words72_t, uint72_t


@struct
class descriptor_boot_t(NamedTuple):
    response: words72_t
    ready: uint1_t
    error: uint1_t


def make_descriptor_boot(words):
    words = tuple(words)
    if len(words) > 64 or any(not 0 <= w < (1 << 72) for w in words):
        raise ValueError('invalid descriptor reference')
    words = words + (0,) * (64-len(words))
    reference, _ = make_ram(uint72_t,64,ports=('r',),read_latency=1,init=words)
    memory = make_words72(64)

    @hw_func
    def boot(write_address: uint6_t, write_data: uint72_t, write_enable: uint1_t,
             read_address: uint6_t, read_enable: uint1_t) -> descriptor_boot_t:
        phase: Reg[uint2_t] = 0  # populate, verify, ready, failed
        cursor: Reg[uint7_t] = 0
        retired: Reg[uint7_t] = 0
        pending: Reg[uint1_t] = 0
        state: uint2_t = phase
        index: uint7_t = cursor
        count: uint7_t = retired
        expected_valid: uint1_t = pending
        loading: uint1_t = state == 0
        checking: uint1_t = state == 1
        ready: uint1_t = state == 2
        issue: uint1_t = (loading | checking) & (index < 64)
        expected = reference(reference.p0_in_t(addr=uint6_t(index),valid=issue))
        pending = issue
        if issue:
            cursor = index + 1
        target_address: uint6_t = write_address
        target_data: uint72_t = write_data
        target_write: uint1_t = 0
        target_read_address: uint6_t = read_address
        target_read: uint1_t = read_enable & ready
        if loading:
            target_address = expected.p0.addr
            target_data = expected.p0.rd_data
            target_write = expected.p0.valid
        if checking:
            target_read_address = uint6_t(index)
            target_read = issue
        actual = memory(target_address,target_data,target_write,target_read_address,target_read)
        if loading | checking:
            if expected.p0.valid != expected_valid:
                phase = 3
            elif checking & (actual.valid != expected_valid):
                phase = 3
            elif expected_valid:
                if (expected.p0.addr != uint6_t(count)) | (checking & (actual.data != expected.p0.rd_data)):
                    phase = 3
                elif count == 63:
                    cursor = 0
                    retired = 0
                    phase = state + 1
                else:
                    retired = count + 1
        if write_enable:
            # This checkpoint accepts no external writes, even after startup.
            phase = 3
        return descriptor_boot_t(response=words72_t(valid=actual.valid & ready,data=actual.data),
            ready=ready,error=state == 3)
    return boot


def make_descriptor_source(words, report):
    boot = make_descriptor_boot(words)

    @hw_func
    def source(write_address: uint6_t, write_data: uint72_t, write_enable: uint1_t,
               read_address: uint6_t, read_enable: uint1_t) -> words72_t:
        out = boot(write_address,write_data,write_enable,read_address,read_enable)
        ready: uint1_t = report(out.ready,out.error)
        return words72_t(valid=out.response.valid & ready,data=out.response.data)
    return source
