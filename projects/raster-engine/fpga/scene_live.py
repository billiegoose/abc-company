# pyright: reportInvalidTypeForm=none
"""Registered flash-idle acknowledgement for the resident service.

The live proxy observes a parked bus; the top routes real application pins
until the host is granted ownership. Acknowledgement requires pause and idle
physical pins, so no application transaction can start after the observation.
This keeps forwarded QSPI timer/FSM logic out of the mailbox grant path without
adding a clock to physical flash I/O.
"""
from pypeline import *
from hardware.QSPI import qspi_flash_byte_io_t
from hardware.live_flash import live_flash_application_t


@hw_func
def observe_quiescent(pins: qspi_flash_byte_io_t, idle: uint1_t, pause: uint1_t) -> uint1_t:
    acknowledged: Reg[uint1_t] = 0
    previous: uint1_t = acknowledged
    acknowledged = pause & idle & pins.cs_n & (~pins.cclk)
    return previous


@hw_func
def register_status(application: live_flash_application_t, starting: uint1_t) -> live_flash_application_t:
    ready: Reg[uint1_t] = 0
    busy: Reg[uint1_t] = 1
    done: Reg[uint1_t] = 0
    error: Reg[uint1_t] = 0
    # A new local reload must reject BEGIN immediately, before the registered
    # busy flag catches up. All other status fields can cross together.
    previous: live_flash_application_t = live_flash_application_t(ready=ready,
        busy=busy | starting, quiescent=application.quiescent, done=done, error=error)
    ready = application.ready
    busy = application.busy
    done = application.done
    error = application.error
    return previous


@hw_func
def parked_flash() -> qspi_flash_byte_io_t:
    return qspi_flash_byte_io_t(cclk=0, cs_n=1, dq0=0, dq1=1, dq2=1, dq3=1,
        dq0_t=1, dq1_t=1, dq2_t=1, dq3_t=1, busy=0, ready=1, done=0,
        read_data=0, error=0, quad_enabled=0, quad_activity=0, quad_write_activity=0)
