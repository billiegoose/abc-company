# pyright: reportInvalidTypeForm=none
"""Four complete computer/GPU ownership cycles, checking both read ports."""
from pypeline import *
from hardware.ram_ownership import (make_ram_ownership, make_clock_owned_ram,
                                   select_memory_clock, synchronize_bit)
PART('xc7a35tcpg236-1')
display_clock: AsyncWire[uint1_t]
passed: Output[uint1_t]
failed: Output[uint1_t]
diagnostic: Output[uint64_t]
request_address: AsyncWire[uint10_t]
request_enable: AsyncWire[uint1_t]
response_a: AsyncWire[uint32_t]
response_b: AsyncWire[uint32_t]
granted: AsyncWire[uint1_t]
release_token: AsyncWire[uint1_t]
release_ack: AsyncWire[uint1_t]
descriptor: AsyncWire[uint8_t]
display_done: AsyncWire[uint1_t]
display_failed: AsyncWire[uint1_t]
_control = make_ram_ownership()
_ram = make_clock_owned_ram(uint32_t, 1024, block=True)


@hw_func
def native_clock() -> uint1_t:
    vhdl("begin\nreturn_output(0) <= clk;")


@hw_func
def shifted_native_clock() -> uint1_t:
    # Ideal 270-degree phase shift at 100 MHz. Physical hardware uses an
    # MMCM output. This transport delay is only for the HDL test fixture.
    vhdl("begin\nreturn_output(0) <= transport clk after 7500 ps;")


@MAIN(100.0)
def computer():
    cpu_phase: Reg[uint2_t] = 0  # fill, display, reclaim, finished
    index: Reg[uint10_t] = 0
    generation: Reg[uint8_t] = 1
    started: Reg[uint1_t] = 0
    acknowledgement: Reg[uint1_t] = 0
    quiet: Reg[uint2_t] = 0
    seen_done: Reg[uint1_t] = 0
    old_stage: uint2_t = cpu_phase
    old_index: uint10_t = index
    old_generation: uint8_t = generation
    old_started: uint1_t = started
    old_quiet: uint2_t = quiet
    control = _control(old_stage == 1, acknowledgement, release_ack, uint1_t(1), uint1_t(1))
    granted = control.display_grant
    release_token = control.display_release
    descriptor = old_generation
    write: uint1_t = (old_stage == 0) & old_started & control.computer_grant
    if write:
        quiet = 0
        if old_index == 63:
            cpu_phase = 1
        else:
            index = old_index + 1
    else:
        if quiet < 3:
            quiet = quiet + 1
        if old_quiet >= 2:
            acknowledgement = control.computer_release
    if old_stage == 0:
        started = 1
    done: uint1_t = synchronize_bit(display_done)
    if (old_stage == 1) & (done != seen_done):
        seen_done = done
        cpu_phase = 2
    if (old_stage == 2) & control.computer_grant:
        if old_generation == 4:
            cpu_phase = 3
        else:
            generation = old_generation + 1
            index = 0
            started = 0
            cpu_phase = 0
    data: uint32_t = ((uint32_t(old_generation) << 24) | (uint32_t(old_index) << 16)
                     | (uint32_t(old_generation) << 8) | uint32_t(old_index))
    computer_memory_clock: uint1_t = shifted_native_clock()
    memory_clock: uint1_t = select_memory_clock(computer_memory_clock, display_clock, control.select_display)
    result = _ram(memory_clock, control.select_display,
        control.computer_grant, control.display_grant,
        _ram.p0_in_t(addr=old_index, wr_data=data, wr_en=write, valid=write),
        _ram.p1_in_t(addr=0, valid=0),
        _ram.p0_in_t(addr=request_address, wr_data=0, wr_en=0, valid=request_enable),
        _ram.p1_in_t(addr=request_address ^ uint10_t(1), valid=request_enable))
    response_a = result.p0.rd_data
    response_b = result.p1.rd_data
    passed = old_stage == 3
    failed = synchronize_bit(display_failed) | control.fault


@MAIN(148.5)
def gpu():
    display_clock = native_clock()
    grant: uint1_t = synchronize_bit(granted)
    token: uint1_t = synchronize_bit(release_token)
    acknowledgement: Reg[uint1_t] = 0
    stopping: Reg[uint1_t] = 0
    quiet: Reg[uint2_t] = 0
    address: Reg[uint6_t] = 0
    phase: Reg[uint2_t] = 0
    checked: Reg[uint7_t] = 0
    complete: Reg[uint1_t] = 0
    epoch: Reg[uint1_t] = 0
    generation: Reg[uint8_t] = 0
    previous_grant: Reg[uint1_t] = 0
    fault: Reg[uint1_t] = 0
    first_mismatch: Reg[uint64_t] = 0
    diagnostic = first_mismatch
    old_address: uint6_t = address
    old_phase: uint2_t = phase
    old_checked: uint7_t = checked
    old_quiet: uint2_t = quiet
    enable: uint1_t = grant & (~stopping) & (~complete)
    request_address = uint10_t(old_address)
    request_enable = enable
    release_ack = acknowledgement
    display_done = epoch
    display_failed = fault
    if grant & (~previous_grant):
        generation = descriptor
    previous_grant = grant
    if token != acknowledgement:
        stopping = 1
    if enable:
        quiet = 0
        phase = old_phase + 1
        if old_phase == 3:
            a: uint32_t = ((uint32_t(generation) << 24) | (uint32_t(old_address) << 16)
                          | (uint32_t(generation) << 8) | uint32_t(old_address))
            neighbor: uint6_t = old_address ^ uint6_t(1)
            b: uint32_t = ((uint32_t(generation) << 24) | (uint32_t(neighbor) << 16)
                          | (uint32_t(generation) << 8) | uint32_t(neighbor))
            if (response_a != a) | (response_b != b):
                if not fault:
                    first_mismatch = (uint64_t(response_a) << 32) | uint64_t(a)
                    if response_a == a:
                        first_mismatch = (uint64_t(response_b) << 32) | uint64_t(b)
                fault = 1
            address = old_address + 1
            checked = old_checked + 1
            if old_checked == 63:
                complete = 1
                epoch = ~epoch
    else:
        if quiet < 3:
            quiet = quiet + 1
        if old_quiet >= 2:
            acknowledgement = token
    if not grant:
        stopping = 0
        address = 0
        phase = 0
        checked = 0
        complete = 0
