# pyright: reportInvalidTypeForm=none
"""One-time loading of only the RDC1 curve section, without scene replacement."""
from pypeline import *
from hardware.file_bus import FILESYSTEM, OPEN, READ, file_command_t, file_port_t
from hardware.mini_filesystem import TYPE_SCENE
from fpga.demand_loader import demand_load_t, uint72_t
from fpga.demand_assets import demand_client_t
from fpga.rounded_format import CURVES_OFFSET, CURVE_WORDS, MAX_LENGTH


@hw_func
def load_flash_curves(port: file_port_t) -> demand_client_t:
    # Claim/open, await handle, issue one bounded read, receive, release,
    # terminal success or failure. No retry and no scene mutation.
    phase: Reg[uint3_t] = 0
    received: Reg[uint11_t] = 0
    failed: Reg[uint1_t] = 0
    state: uint3_t = phase
    count: uint11_t = received
    error: uint1_t = failed
    idle: uint1_t = port.ready & (~port.file.busy)
    write: uint1_t = 0
    issue: uint1_t = 0
    operation: uint2_t = READ
    if state == 0:
        operation = OPEN
        issue = port.granted & idle
        if issue:
            phase = 1
    elif state == 1:
        if idle:
            if port.file.error | (~port.file.opened) | (port.file.object_type != TYPE_SCENE) | (port.file.length < CURVES_OFFSET+CURVE_WORDS) | (port.file.length > MAX_LENGTH):
                failed = 1
                phase = 4
            else:
                phase = 2
    elif state == 2:
        issue = idle
        if issue:
            phase = 3
    elif state == 3:
        if port.file.error:
            failed = 1
        if port.file.valid:
            if (count >= CURVE_WORDS) | (port.file.data > 3):
                failed = 1
            elif not (error | port.file.error):
                write = 1
                received = count + 1
        if idle & (~port.file.valid):
            if count != CURVE_WORDS:
                failed = 1
            phase = 4
    elif state == 4:
        if not port.file.busy:
            phase = 5
    command = file_command_t(valid=issue,destination=FILESYSTEM,
        operation=operation,offset=uint24_t(CURVES_OFFSET),length=uint13_t(CURVE_WORDS),
        claim=state < 5,release=state == 4)
    assets = demand_load_t(ready=(state == 5) & (~error),error=error,
        palette_write=0,edge_write=0,text_write=0,codepoint_write=0,
        index=uint12_t(count),data=uint72_t(port.file.data),edge_count=0,
        text_count=0,codepoint_count=0,font_layout=0,curve_write=write)
    return demand_client_t(command=command,assets=assets,busy=state < 5,
        done=state == 4,error=error)
