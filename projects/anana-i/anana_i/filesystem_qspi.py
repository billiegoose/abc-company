# pyright: reportInvalidTypeForm=none
"""Single protected flash owner: verify QE, then exclusively pack QOR bursts."""
from pypeline import *
from hardware.QSPI import flash_byte_io, qspi_flash_byte_io_t
from hardware.qspi_burst import read_burst
from anana_i.filesystem import block_request_t, block_return_t, make_filesystem_fabric, verify_t
from anana_i.channels import request_t, response_t, payload_t
from anana_i.crossbar import attestation_t
from anana_i.journal_record import uint512_t
from anana_i.error_codes import QSPI_QUAD_DISABLED, QSPI_STARTUP_FAILED, DEADLINE


@struct
class lane_t(NamedTuple):
    pins: qspi_flash_byte_io_t
    result: block_return_t


@hw_func
def private_qspi(dq: uint4_t, request: block_request_t, reset: uint1_t) -> lane_t:
    verified: Reg[uint1_t] = 0
    fault: Reg[uint16_t] = 0
    busy: Reg[uint1_t] = 0
    age: Reg[uint11_t] = 0
    size: Reg[uint7_t] = 0
    received: Reg[uint7_t] = 0
    pack: Reg[uint512_t] = 0
    padding: Reg[uint7_t] = 0
    finish_error: Reg[uint1_t] = 0
    was_verified: uint1_t = verified
    # The generic startup engine is never offered an array operation; its
    # register programming branch is disabled by constant verify_only=1.
    startup = flash_byte_io(dq, uint2_t(0), uint32_t(0), uint8_t(0), reset, uint1_t(1))
    ready: uint1_t = was_verified & (~busy) & (fault == 0) & (~reset)
    accept: uint1_t = request.valid & ready
    good_length: uint1_t = (request.length != 0) & (request.length <= 64)
    burst = read_burst(dq, accept & good_length, request.address, uint13_t(request.length), reset)
    out: block_return_t
    out.ready = ready
    out.boot_ready = was_verified & (fault == 0)
    if accept:
        if good_length:
            busy = 1
            age = 0
            size = request.length
            received = 0
            pack = 0
            padding = 0
            finish_error = 0
        else:
            # Malformed private lane commands are rejected without driving flash.
            fault = QSPI_STARTUP_FAILED
    elif busy:
        age = age + 1
        if padding != 0:
            # Every missing byte is removed by a fixed shift, avoiding a wide
            # variable barrel shifter. The short wire read saves 20 clocks per
            # missing byte, more than the one alignment clock consumed here.
            pack = pack >> 8
            padding = padding - 1
            if padding == 0:
                out.valid = 1
                out.error = finish_error
                out.data = pack
                busy = 0
        else:
            if burst.valid:
                pack = (pack >> 8) | (uint512_t(burst.pins.read_data) << 504)
                received = received + 1
            if burst.pins.done:
                finish_error = burst.pins.error | (received != size)
                if size == 64:
                    out.valid = 1
                    out.error = finish_error
                    out.data = pack
                    busy = 0
                else:
                    padding = 64 - size
        if age >= 1718 and busy:
            # Timeout is not a fence. Keep the owner occupied and fail stop.
            fault = DEADLINE
    if not was_verified and startup.ready and fault == 0:
        if not startup.quad_enabled:
            fault = QSPI_QUAD_DISABLED if startup.error else QSPI_STARTUP_FAILED
        elif startup.error:
            fault = QSPI_STARTUP_FAILED
        else:
            verified = 1
    pins: qspi_flash_byte_io_t
    if was_verified:
        pins = burst.pins
    else:
        pins = startup
    if reset:
        busy = 0
        fault = 0
        verified = 0
        padding = 0
        empty: block_return_t
        out = empty
    out.boot_fault = fault
    return lane_t(pins=pins, result=out)


def make_qspi_filesystem_fabric(topology, lifecycle_sources=()):
    lane = next(r.service for r in topology.routes if r.path == (2,))
    if lane < 0 or topology.budgets[lane] != 160000000000:
        raise ValueError("physical FS must reserve the full uncached resolve deadline")
    compose, result_t = make_filesystem_fabric(topology, lifecycle_sources)
    n = len(topology.ports)

    @struct
    class machine_t(NamedTuple):
        pins: qspi_flash_byte_io_t
        request_ready: uint1_t[n]
        cancel_ready: uint1_t[n]
        response_valid: uint1_t[n]
        response: response_t[n]
        payload_valid: uint1_t[n]
        payload: payload_t[n]
        mounted: uint1_t
        fault: uint16_t
        idle: uint1_t
        verify_ready: uint1_t
        verify_done: uint1_t
        verify_status: uint8_t

    @pipeline_latency(0)
    def machine(dq: uint4_t, requests: request_t[n], valid: uint1_t[n], attest: attestation_t[n],
                controls: request_t[n], control_valid: uint1_t[n], response_ready: uint1_t[n],
                payload_ready: uint1_t[n], domain: uint64_t, reset: uint1_t,
                verify: verify_t, inspection_admin: uint1_t) -> machine_t:
        command: Reg[block_request_t]
        lane = private_qspi(dq, command, reset)
        result = compose(requests, valid, attest, controls, control_valid, response_ready,
                         payload_ready, domain, reset, lane.result, verify, inspection_admin)
        command = result.block
        out: machine_t
        for i in range(n):
            out.request_ready[i] = result.request_ready[i]
            out.cancel_ready[i] = result.cancel_ready[i]
            out.response_valid[i] = result.response_valid[i]
            out.response[i] = result.response[i]
            out.payload_valid[i] = result.payload_valid[i]
            out.payload[i] = result.payload[i]
        out.pins = lane.pins
        out.mounted = result.mounted
        out.fault = result.fault
        out.idle = result.idle
        out.verify_ready = result.verify_ready
        out.verify_done = result.verify_done
        out.verify_status = result.verify_status
        return out
    return machine, machine_t
