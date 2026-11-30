# pyright: reportInvalidTypeForm=none
"""Copy a named RDC2 file into ordinary RAM, without touching raster assets.

The caller owns the RAM. A successful completion describes an immutable
candidate, not a displayed scene. The file handle is released before the
candidate is passed to the RAM consumer.
"""
from pypeline import *
from hardware.file_bus import FILESYSTEM, OPEN, READ, file_command_t, file_port_t
from hardware.mini_filesystem import TYPE_SCENE, uint128_t
from fpga.rounded_format import RDC2_CODEPOINTS_OFFSET, RDC2_MAX_LENGTH


@struct
class scene_ingest_t(NamedTuple):
    command: file_command_t
    write: uint1_t
    address: uint15_t
    data: uint8_t
    length: uint16_t
    digest: uint128_t
    done: uint1_t
    error: uint1_t
    unchanged: uint1_t


@hw_func
def ingest_scene_file(port: file_port_t, start: uint1_t,
                      active_valid: uint1_t, active_digest: uint128_t) -> scene_ingest_t:
    # Idle, open, metadata, transfer, drain on failure, release, complete.
    phase: Reg[uint3_t] = 0
    length: Reg[uint16_t] = 0
    digest: Reg[uint128_t] = 0
    offset: Reg[uint16_t] = 0
    received: Reg[uint16_t] = 0
    waiting: Reg[uint1_t] = 0
    bad: Reg[uint1_t] = 0
    same: Reg[uint1_t] = 0
    state: uint3_t = phase
    size: uint16_t = length
    base: uint16_t = offset
    count: uint16_t = received
    inflight: uint1_t = waiting
    left: uint16_t = size-base
    chunk: uint13_t = 4096
    if left < 4096:
        chunk = uint13_t(left)
    idle: uint1_t = port.ready & (~port.file.busy)
    issue: uint1_t = (state == 3) & (~inflight) & (left != 0) & idle
    byte_valid: uint1_t = (state == 3) & inflight & port.file.valid & (~port.file.error)
    write: uint1_t = byte_valid & (count < size)
    next_count: uint16_t = count + uint16_t(byte_valid)
    if state == 0:
        if start:
            length = 0
            digest = 0
            offset = 0
            received = 0
            waiting = 0
            bad = 0
            same = 0
            phase = 1
    elif state == 1:
        if port.ready:
            phase = 2
    elif state == 2:
        if idle:
            if (port.file.error | (~port.file.opened) | (port.file.object_type != TYPE_SCENE) |
                    (port.file.length < RDC2_CODEPOINTS_OFFSET) | (port.file.length > RDC2_MAX_LENGTH)):
                bad = 1
                phase = 5
            elif active_valid & (port.digest == active_digest):
                same = 1
                phase = 5
            else:
                length = uint16_t(port.file.length)
                digest = port.digest
                phase = 3
    elif state == 3:
        if byte_valid:
            received = next_count
        if port.file.error | (byte_valid & (~write)):
            bad = 1
            phase = 4
        elif issue:
            waiting = 1
        elif inflight & idle:
            if next_count != base+uint16_t(chunk):
                bad = 1
                phase = 5
            else:
                offset = base+uint16_t(chunk)
                waiting = 0
        elif (~inflight) & (left == 0):
            bad = count != size
            phase = 5
    elif state == 4:
        if not port.file.busy:
            phase = 5
    elif state == 5:
        phase = 6
    elif state == 6:
        # The shared arbiter may register the release one cycle later.
        if not port.granted:
            phase = 0
    operation: uint2_t = READ
    if state == 1:
        operation = OPEN
    command = file_command_t(valid=((state == 1) & port.granted) | issue,
        destination=FILESYSTEM, operation=operation, offset=uint24_t(base), length=chunk,
        claim=(state != 0) & (state < 6), release=state == 5)
    return scene_ingest_t(command=command, write=write, address=uint15_t(count),
        data=port.file.data, length=size, digest=digest, done=(state == 6) & (~port.granted),
        error=bad, unchanged=same)
