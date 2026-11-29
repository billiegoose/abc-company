# pyright: reportInvalidTypeForm=none
"""One-shot filesystem population of the production single-port entrant RAM."""
from pypeline import *
from fpga.demand_loader import demand_load_t
from fpga.endpoint_sort import uint56_t
from fpga.geometry_memory import make_data_ram


@struct
class entrant_boot_t(NamedTuple):
    data: uint56_t
    address: uint9_t
    valid: uint1_t
    ready: uint1_t
    error: uint1_t
    fault_code: uint16_t



def make_runtime_entrant_ram():
    """Single-port 512 x 56 RAM backed by two independent data-only banks.

    Preserve the original read-first, one-cycle request/response interface.
    No baked reference, boot-only restriction, or extra register stage.
    """
    interface, _ = make_data_ram(uint56_t,512,ports=('rw',))
    entry_low, _ = make_data_ram(uint32_t,512,ports=('rw',))
    entry_high, _ = make_data_ram(uint24_t,512,ports=('rw',))
    input_t = interface.p0_in_t
    output_t = interface.p0_out_t
    result_t = interface.out_t

    @hw_func
    def runtime_entry(p0: input_t) -> result_t:
        low = entry_low(entry_low.p0_in_t(addr=p0.addr,
            wr_data=uint32_t(p0.wr_data),wr_en=p0.wr_en,valid=p0.valid))
        high = entry_high(entry_high.p0_in_t(addr=p0.addr,
            wr_data=uint24_t(p0.wr_data >> 32),wr_en=p0.wr_en,valid=p0.valid))
        data: uint56_t = uint56_t(low.p0.rd_data) | (uint56_t(high.p0.rd_data) << 32)
        written: uint56_t = uint56_t(low.p0.wr_data) | (uint56_t(high.p0.wr_data) << 32)
        valid: uint1_t = low.p0.valid & high.p0.valid & (low.p0.addr == high.p0.addr)
        return result_t(p0=output_t(addr=low.p0.addr,wr_data=written,
            wr_en=low.p0.wr_en & high.p0.wr_en,valid=valid,rd_data=data))
    runtime_entry.p0_in_t = input_t
    runtime_entry.p0_out_t = output_t
    runtime_entry.out_t = result_t
    return runtime_entry


def make_entrant_flash_boot(words):
    words = tuple(words)
    if len(words) > 512 or any(not 0 <= w < (1 << 56) for w in words):
        raise ValueError('invalid entrant reference')
    count = len(words)
    first_word = words[0] if words else 0
    # Keep the logical interface, but avoid writable RAMB36 SDP x72.
    # The standalone physical probe qualified these two RAMB18 banks.
    interface, _ = make_data_ram(uint56_t,512,ports=('rw',))
    entry_low, _ = make_data_ram(uint32_t,512,ports=('rw',))
    entry_high, _ = make_data_ram(uint24_t,512,ports=('rw',))
    reference, _ = make_data_ram(uint56_t,512,ports=('r',),init=words)

    @hw_func
    def boot(assets: demand_load_t, read_address: uint9_t, read_enable: uint1_t,
             competing_write: uint1_t = 0) -> entrant_boot_t:
        phase: Reg[uint2_t] = 0
        written: Reg[uint10_t] = 0
        cursor: Reg[uint10_t] = 0
        retired: Reg[uint10_t] = 0
        pending: Reg[uint1_t] = 0
        first_fault: Reg[uint16_t] = 0
        first_written: Reg[uint56_t] = 0
        state: uint2_t = phase
        fault_code: uint16_t = first_fault
        cause: uint16_t = 0
        n: uint10_t = written
        index: uint10_t = cursor
        checked: uint10_t = retired
        expected_valid: uint1_t = pending
        loading: uint1_t = state == 0
        checking: uint1_t = state == 1
        ready: uint1_t = state == 2
        # RDC1 always copies all 512 physical slots, including zero padding.
        ordered: uint1_t = (n < 512) & (assets.index == uint12_t(n))
        padding_ok: uint1_t = (n < count) | (assets.data == 0)
        write: uint1_t = loading & assets.edge_write & ordered & padding_ok & (assets.data < (1 << 56)) & (~assets.ready) & (~assets.error) & (~competing_write)
        issue: uint1_t = checking & (index < 512)
        expected = reference(reference.p0_in_t(addr=uint9_t(index),valid=issue))
        pending = issue
        if issue:
            cursor = index + 1
        address: uint9_t = read_address
        read: uint1_t = ready & read_enable
        if checking:
            address = uint9_t(index)
            read = issue
        if write:
            address = uint9_t(assets.index)
        low = entry_low(entry_low.p0_in_t(addr=address,wr_data=uint32_t(assets.data),wr_en=write,valid=write | read))
        high = entry_high(entry_high.p0_in_t(addr=address,wr_data=uint24_t(assets.data >> 32),wr_en=write,valid=write | read))
        actual_data: uint56_t = uint56_t(low.p0.rd_data) | (uint56_t(high.p0.rd_data) << 32)
        actual_address: uint9_t = low.p0.addr
        actual_valid: uint1_t = low.p0.valid & high.p0.valid & (low.p0.addr == high.p0.addr)
        if write:
            written = n + 1
            if n == 0:
                first_written = uint56_t(assets.data)
        if loading & assets.ready:
            if (n == 512) & (assets.edge_count == count) & (~assets.edge_write):
                phase = 1
            else:
                phase = 3
                cause = uint16_t(0x4000) | uint16_t(n)
        if checking:
            if (expected.p0.valid != expected_valid) | (low.p0.valid != expected_valid) | (high.p0.valid != expected_valid):
                phase = 3
                cause = uint16_t(0x5000) | uint16_t(checked)
            elif expected_valid:
                if (expected.p0.addr != uint9_t(checked)) | (low.p0.addr != uint9_t(checked)) | (high.p0.addr != uint9_t(checked)) | (actual_data != expected.p0.rd_data):
                    phase = 3
                    if (expected.p0.addr != uint9_t(checked)) | (low.p0.addr != uint9_t(checked)) | (high.p0.addr != uint9_t(checked)):
                        cause = uint16_t(0x6000) | uint16_t(checked)
                    else:
                        cause = uint16_t(0x7000) | uint16_t(checked)
                        if checked == 0:
                            # Independent constant, not a second RAM read.
                            first_expected: uint56_t = uint56_t(first_word)
                            flags: uint16_t = uint16_t(actual_data != first_expected)
                            flags = flags | (uint16_t(expected.p0.rd_data != first_expected) << 1)
                            flags = flags | (uint16_t(first_written != first_expected) << 2)
                            flags = flags | (uint16_t(actual_data == 0) << 3)
                            flags = flags | (uint16_t(expected.p0.rd_data == 0) << 4)
                            cause = uint16_t(0x7A00) | flags
                elif checked == 511:
                    phase = 2
                else:
                    retired = checked + 1
        if assets.error | competing_write | (assets.edge_write & (~write)):
            phase = 3
            if assets.error:
                cause = uint16_t(0x9000) | uint16_t(n)
            elif competing_write:
                cause = uint16_t(0x8000) | uint16_t(read_address)
            elif loading & ordered & ((~padding_ok) | (assets.data >= (1 << 56))):
                cause = uint16_t(0x3000) | uint16_t(assets.index)
            else:
                cause = uint16_t(0x2000) | uint16_t(assets.index)
        # Preserve the first failing observation, even if later inputs fail.
        if (fault_code == 0) & (cause != 0):
            first_fault = cause
        return entrant_boot_t(data=actual_data,address=actual_address,valid=actual_valid & ready,ready=ready,error=state == 3,fault_code=fault_code)
    boot.p0_in_t = interface.p0_in_t
    boot.p0_out_t = interface.p0_out_t
    boot.out_t = interface.out_t
    return boot


def make_entrant_flash_source(words, read_assets, report):
    boot = make_entrant_flash_boot(words)
    input_t = boot.p0_in_t
    output_t = boot.p0_out_t
    result_t = boot.out_t

    @hw_func
    def source(p0: input_t) -> result_t:
        out = boot(read_assets(),p0.addr,p0.valid,p0.wr_en)
        ready: uint1_t = report(out.ready,out.error,out.fault_code)
        return result_t(p0=output_t(addr=out.address,wr_data=0,wr_en=0,valid=out.valid & ready,rd_data=out.data))
    source.p0_in_t = input_t
    return source
