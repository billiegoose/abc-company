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
        else:
            # Malformed private lane commands are rejected without driving flash.
            fault = QSPI_STARTUP_FAILED
    elif busy:
        age = age + 1
        if burst.valid:
            # Fixed shift wiring, byte order is little-endian in the block.
            pack = (pack >> 8) | (uint512_t(burst.pins.read_data) << 504)
            received = received + 1
        if burst.pins.done:
            out.valid = 1
            out.error = burst.pins.error | (received != size)
            # The partial block is aligned and padded only once, at completion.
            out.data = pack >> (uint10_t(64-size) << 3)
            busy = 0
        elif age >= 1718:
            # Timeout is not a fence. Keep the owner occupied and fail stop.
            fault = DEADLINE
    if not was_verified and startup.ready and fault == 0:
        if not startup.quad_enabled:
            fault = QSPI_QUAD_DISABLED if startup.error else QSPI_STARTUP_FAILED
        elif startup.error:
            fault = QSPI_STARTUP_FAILED
        else:
            verified = 1
    pins = burst.pins if was_verified else startup
    if reset:
        busy = 0
        fault = 0
        verified = 0
        empty: block_return_t
        out = empty
    out.boot_fault = fault
    return lane_t(pins=pins, result=out)


def make_qspi_filesystem_fabric(topology, lifecycle_sources=()):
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
        return machine_t(pins=lane.pins, request_ready=result.request_ready,
            cancel_ready=result.cancel_ready, response_valid=result.response_valid, response=result.response,
            payload_valid=result.payload_valid, payload=result.payload, mounted=result.mounted, fault=result.fault,
            idle=result.idle, verify_ready=result.verify_ready, verify_done=result.verify_done, verify_status=result.verify_status)
    return machine, machine_t
