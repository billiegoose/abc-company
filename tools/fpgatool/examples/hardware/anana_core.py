# pyright: reportInvalidTypeForm=none
"""ANANA foundation: one read-only MFS1 mount and persistent first-fault policy.

No application assets, host transport, or array write operations are needed.
A successful mount means the format header is valid, not that every file has
been verified. QE must be externally provisioned; startup only verifies it.
"""
from pypeline import *
from hardware.fault_reporter import fault_reporter, fault_display_t
from hardware.mini_filesystem import make_filesystem_reader, file_bank_read_t
from hardware.QSPI import qspi_flash_byte_io_t

from hardware.error_codes import NO_FAULT


@struct
class core_boot_t(NamedTuple):
    ready: uint1_t
    failed: uint1_t
    request: uint1_t
    fault_code: uint16_t
    display: fault_display_t


@hw_func
def core_boot_policy(mount_done: uint1_t, mount_fault: uint16_t,
                     fault_enable: uint1_t, fault_code: uint16_t) -> core_boot_t:
    issued: Reg[uint1_t] = 0
    ready: Reg[uint1_t] = 0
    failed: Reg[uint1_t] = 0
    boot_fault: Reg[uint16_t] = NO_FAULT
    previously_issued: uint1_t = issued
    request: uint1_t = ~previously_issued
    issued = 1
    if previously_issued & (~ready) & (~failed):
        if mount_fault != NO_FAULT:
            failed = 1
            boot_fault = mount_fault
        elif mount_done:
            ready = 1
    code: uint16_t = fault_code
    if failed:
        code = boot_fault
    # Application faults are admissible only after successful boot; a broken
    # platform must always display its own failure rather than an app fault.
    display = fault_reporter(failed | (ready & fault_enable & (fault_code != NO_FAULT)), code)
    return core_boot_t(ready=ready, failed=failed, request=request,
                       fault_code=boot_fault, display=display)


@struct
class anana_core_t(NamedTuple):
    ready: uint1_t
    failed: uint1_t
    flash: qspi_flash_byte_io_t
    files: file_bank_read_t
    command_ready: uint1_t
    command_rejected: uint1_t
    boot_fault: uint16_t
    display: fault_display_t


def make_anana_core(filenames=()):
    """One flash owner, with an optional compile-time bank of application names.

    Mount runs once at power-on. After ready, the application may issue a
    single-cycle open or read request while command_ready is high. Requests
    must be mutually exclusive; selection must index the declared names.
    A malformed command presented while ready is rejected without touching
    flash and reported through command_rejected on that cycle.
    The client must consume every valid byte. File errors are returned to the
    client, which decides whether to report a persistent application fault.
    No abort, write, erase, raw-address or JTAG command is exposed here.
    """
    reader = make_filesystem_reader(filenames, require_provisioned_quad=True)
    clients = int(bool(filenames))
    name_count = len(filenames)

    @hw_func
    def core(dq: uint4_t, fault_enable: uint1_t, fault_code: uint16_t,
             open_request: uint1_t = 0, read_request: uint1_t = 0,
             selection: uint2_t = 0, offset: uint24_t = 0,
             length: uint13_t = 0) -> anana_core_t:
        mount_request: Reg[uint1_t] = 0
        commands_enabled: Reg[uint1_t] = 0
        reader_busy: Reg[uint1_t] = 1
        accept: uint1_t = commands_enabled & (~reader_busy) & uint1_t(clients)
        opening: uint1_t = accept & open_request & (~read_request) & (uint3_t(selection) < uint3_t(name_count))
        reading: uint1_t = accept & read_request & (~open_request)
        rejected: uint1_t = accept & (open_request | read_request) & (~opening) & (~reading)
        result = reader(dq, opening, reading, offset, length, uint1_t(0),
                        selection, mount_request)
        volume = result.file
        # Prevent another request until the registered busy indication catches
        # up with the accepted pulse. The owner observes all commands in order.
        reader_busy = volume.busy | opening | reading
        boot = core_boot_policy(volume.done, result.fault_code, fault_enable, fault_code)
        mount_request = boot.request
        commands_enabled = boot.ready
        return anana_core_t(ready=boot.ready, failed=boot.failed,
                            flash=volume.flash, files=result,
                            command_ready=accept, command_rejected=rejected,
                            boot_fault=boot.fault_code, display=boot.display)

    return core
