# pyright: reportInvalidTypeForm=none
"""Connect independent flash ingestion and RAM scene submission actors.

Only this adapter arbitrates the ordinary scene RAM. A future CPU can
replace the ingestion actor without changing the raster commit protocol.
"""
from pypeline import *
from hardware.file_bus import file_port_t
from hardware.mini_filesystem import uint128_t
from fpga.demand_assets import demand_client_t
from fpga.geometry_memory import make_data_ram
from fpga.scene_file_ingest import ingest_scene_file
from fpga.scene_ram_commit import commit_ram_scene, scene_ram_response_t

_stage, _ = make_data_ram(uint8_t, 32768, ports=('rw',))


@hw_func
def load_staged_rounded_scene(port: file_port_t, reload: uint1_t,
                              clear_error: uint1_t, copy_granted: uint1_t,
                              font_layout: uint32_t, retire_window: uint1_t) -> demand_client_t:
    # 0 idle, 1 start ingestion (also initial boot), 2 ingest,
    # 3 submit immutable RAM, 4 commit, 5 report completion.
    phase: Reg[uint3_t] = 1
    active_digest: Reg[uint128_t] = 0
    candidate_digest: Reg[uint128_t] = 0
    candidate_length: Reg[uint16_t] = 0
    active_valid: Reg[uint1_t] = 0
    bad: Reg[uint1_t] = 0
    response: Reg[scene_ram_response_t]
    state: uint3_t = phase
    old_error: uint1_t = bad
    ingest = ingest_scene_file(port,state == 1,active_valid,active_digest)
    commit = commit_ram_scene(response,state == 3,candidate_length,retire_window,
                              copy_granted,font_layout)
    write: uint1_t = (state == 2) & ingest.write
    read: uint1_t = (state == 4) & commit.read
    address: uint15_t = commit.address
    if write:
        address = ingest.address
    ram = _stage(_stage.p0_in_t(addr=address,wr_data=ingest.data,wr_en=write,valid=write | read))
    response = scene_ram_response_t(valid=ram.p0.valid & (~ram.p0.wr_en),
                                    address=ram.p0.addr,data=ram.p0.rd_data)
    if state == 0:
        if reload:
            phase = 1
    elif state == 1:
        bad = 0
        phase = 2
    elif state == 2:
        if ingest.done:
            if ingest.error | ingest.unchanged:
                bad = ingest.error
                phase = 5
            else:
                candidate_digest = ingest.digest
                candidate_length = ingest.length
                phase = 3
    elif state == 3:
        phase = 4
    elif state == 4:
        if commit.done:
            bad = commit.error
            active_valid = commit.assets.ready
            if not commit.error:
                active_digest = candidate_digest
            phase = 5
    elif state == 5:
        phase = 0
    if clear_error:
        bad = 0
    return demand_client_t(command=ingest.command,assets=commit.assets,
        busy=state != 0,done=state == 5,error=old_error)
