# pyright: reportInvalidTypeForm=none
"""Two addressed file clients sharing one MFS1 lookup/quad-read engine.

Commands use VALID/READY. The owner keeps its immutable handle across reads,
including a preflight/vblank copy pair. Payload TREADY is tied high: an armed
consumer accepts every registered valid byte, at most one per twenty clocks.
There is no payload FIFO or duplicated filesystem/QSPI engine.
"""
from pypeline import *
from hardware.QSPI import qspi_flash_byte_io_t
from hardware.mini_filesystem import make_file_reader_bank, file_read_t, uint128_t

FILESYSTEM = 0
FONT = 1
SCENE = 2
OPEN = 0
READ = 1
ABORT = 2


@struct
class file_command_t(NamedTuple):
    valid: uint1_t
    destination: uint2_t
    operation: uint2_t
    offset: uint24_t
    length: uint13_t
    claim: uint1_t
    release: uint1_t


@struct
class file_port_t(NamedTuple):
    destination: uint2_t
    granted: uint1_t
    ready: uint1_t
    file: file_read_t
    digest: uint128_t


@struct
class file_bus_t(NamedTuple):
    font: file_port_t
    scene: file_port_t
    flash: qspi_flash_byte_io_t
    busy: uint1_t


@hw_func
def idle_file() -> file_read_t:
    pins: qspi_flash_byte_io_t = qspi_flash_byte_io_t(cclk=0, cs_n=1, dq0=0, dq0_t=1,
        dq1=1, dq1_t=1, dq2=1, dq2_t=1, dq3=1, dq3_t=1,
        read_data=0, ready=1, busy=0, done=0, error=0,
        quad_enabled=1, quad_activity=0, quad_write_activity=0)
    return file_read_t(flash=pins, opened=0, object_type=0, length=0,
                       busy=1, error=0, data=0, valid=0, done=0)


def make_file_arbiter(font_name='Anana-Regular-v2.bin', scene_name='scene.bin',
                      initialize_flash=True):
    reader = make_file_reader_bank((font_name, scene_name), initialize_flash)

    @hw_func
    def arbitrate(dq: uint4_t, font: file_command_t, scene: file_command_t,
                  pause: uint1_t) -> file_bus_t:
        owner: Reg[uint2_t] = 0
        command_phase: Reg[uint2_t] = 0  # command ready, issue latency, wait for completion
        settling: Reg[uint3_t] = 0
        open_request: Reg[uint1_t] = 0
        read_request: Reg[uint1_t] = 0
        abort_request: Reg[uint1_t] = 0
        offset: Reg[uint24_t] = 0
        length: Reg[uint13_t] = 0
        cycle_owner: uint2_t = owner
        cycle_stage: uint2_t = command_phase
        selected: uint2_t = 0
        if cycle_owner == SCENE:
            selected = 1
        response = reader(dq, open_request, read_request, offset, length,
                          abort_request, selected, uint1_t(0))
        open_request = 0
        read_request = 0
        abort_request = 0
        command = font
        if cycle_owner == SCENE:
            command = scene
        ready: uint1_t = (cycle_owner != 0) & (cycle_stage == 0) & (~response.file.busy) & (~pause)
        if cycle_owner == 0:
            if not pause:
                # Fixed subsystem order breaks simultaneous claims. Ownership
                # lasts through the complete client operation, not one byte.
                if font.claim & (~font.release):
                    owner = FONT
                elif scene.claim & (~scene.release):
                    owner = SCENE
        elif cycle_stage == 1:
            if settling == 0:
                command_phase = 2
            else:
                settling = settling - 1
        elif cycle_stage == 2:
            if not response.file.busy:
                command_phase = 0
        elif command.release & (~response.file.busy):
            owner = 0
        elif command.valid & ready:
            if command.destination == FILESYSTEM:
                offset = command.offset
                length = command.length
                open_request = command.operation == OPEN
                read_request = command.operation == READ
                abort_request = command.operation == ABORT
                command_phase = 1
                settling = 3
        issuing: uint1_t = command.valid & ready
        active = file_read_t(flash=response.file.flash,
            opened=response.file.opened, object_type=response.file.object_type,
            length=response.file.length,
            busy=uint1_t(cycle_stage != 0) | response.file.busy | issuing,
            error=response.file.error, data=response.file.data,
            valid=response.file.valid, done=response.file.done)
        font_file: file_read_t = idle_file()
        scene_file: file_read_t = idle_file()
        font_digest: uint128_t = 0
        scene_digest: uint128_t = 0
        if cycle_owner == FONT:
            font_file = active
            font_digest = response.digest
        elif cycle_owner == SCENE:
            scene_file = active
            scene_digest = response.digest
        font_port = file_port_t(destination=FONT, granted=uint1_t(cycle_owner == FONT),
            ready=ready & (cycle_owner == FONT), file=font_file, digest=font_digest)
        scene_port = file_port_t(destination=SCENE, granted=uint1_t(cycle_owner == SCENE),
            ready=ready & (cycle_owner == SCENE), file=scene_file, digest=scene_digest)
        return file_bus_t(font=font_port, scene=scene_port, flash=response.file.flash,
                          busy=uint1_t(cycle_owner != 0) | response.file.busy)

    return arbitrate
