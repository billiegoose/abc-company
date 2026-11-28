# pyright: reportInvalidTypeForm=none
"""Exercise the existing byte-banked descriptor memory before frame admission."""
from pypeline import *
from ram import make_ram
from fpga.demand_words import make_words72, words72_t, uint72_t
from fpga.demand_loader import demand_load_t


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


def make_descriptor_flash_boot(words):
    """One-time external population of the same nine-bank destination."""
    words = tuple(words)
    if len(words) > 64 or any(not 0 <= w < (1 << 72) for w in words):
        raise ValueError('invalid descriptor reference')
    words = words + (0,) * (64-len(words))
    reference, _ = make_ram(uint72_t,64,ports=('r',),read_latency=1,init=words)
    memory = make_words72(64)

    @hw_func
    def boot(write_address: uint6_t, write_data: uint72_t, write_enable: uint1_t,
             read_address: uint6_t, read_enable: uint1_t,
             complete: uint1_t, loader_error: uint1_t) -> descriptor_boot_t:
        phase: Reg[uint2_t] = 0
        written: Reg[uint7_t] = 0
        cursor: Reg[uint7_t] = 0
        retired: Reg[uint7_t] = 0
        pending: Reg[uint1_t] = 0
        state: uint2_t = phase
        count: uint7_t = written
        index: uint7_t = cursor
        checked: uint7_t = retired
        expected_valid: uint1_t = pending
        loading: uint1_t = state == 0
        checking: uint1_t = state == 1
        ready: uint1_t = state == 2
        ordered: uint1_t = (count < 64) & (write_address == uint6_t(count))
        write: uint1_t = loading & write_enable & ordered & (~complete) & (~loader_error)
        issue: uint1_t = checking & (index < 64)
        expected = reference(reference.p0_in_t(addr=uint6_t(index),valid=issue))
        pending = issue
        if issue:
            cursor = index + 1
        target_read_address: uint6_t = read_address
        target_read: uint1_t = read_enable & ready
        if checking:
            target_read_address = uint6_t(index)
            target_read = issue
        actual = memory(write_address,write_data,write,target_read_address,target_read)
        if write:
            written = count + 1
        if loading & complete:
            if (count == 64) & (~write_enable):
                phase = 1
            else:
                phase = 3
        if checking:
            if (expected.p0.valid != expected_valid) | (actual.valid != expected_valid):
                phase = 3
            elif expected_valid:
                if (expected.p0.addr != uint6_t(checked)) | (actual.data != expected.p0.rd_data):
                    phase = 3
                elif checked == 63:
                    phase = 2
                else:
                    retired = checked + 1
        if loader_error | (write_enable & (~write)):
            phase = 3
        return descriptor_boot_t(response=words72_t(valid=actual.valid & ready,data=actual.data),
            ready=ready,error=state == 3)
    return boot


def make_descriptor_flash_adapter(words):
    """Only descriptor records from the full-width production decoder may write."""
    boot = make_descriptor_flash_boot(words)

    @hw_func
    def adapter(assets: demand_load_t, competing_write: uint1_t,
                read_address: uint6_t, read_enable: uint1_t) -> descriptor_boot_t:
        invalid: uint1_t = competing_write | (assets.text_write & (assets.index >= 64))
        return boot(uint6_t(assets.index), assets.data, assets.text_write & (~invalid),
                    read_address, read_enable, assets.ready, assets.error | invalid)
    return adapter


def make_descriptor_flash_source(words, read_assets, report):
    adapter = make_descriptor_flash_adapter(words)

    @hw_func
    def source(write_address: uint6_t, write_data: uint72_t, write_enable: uint1_t,
               read_address: uint6_t, read_enable: uint1_t) -> words72_t:
        out = adapter(read_assets(), write_enable, read_address, read_enable)
        ready: uint1_t = report(out.ready, out.error)
        return words72_t(valid=out.response.valid & ready, data=out.response.data)
    return source
