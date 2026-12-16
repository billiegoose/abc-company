# pyright: reportInvalidTypeForm=none
from pypeline import *
import fpgatool_board.basys3.part35t
from hardware.pypeline_parity import drive_indicators


@hw_func
def mix(x: uint32_t, y: uint32_t) -> uint8_t:
    a: uint32_t = x + y
    b: uint32_t = (a ^ uint32_t(a >> 16)) + y
    c: uint32_t = (b ^ uint32_t(b << 13)) + a
    d: uint32_t = (c ^ uint32_t(c >> 9)) + b
    e: uint32_t = (d ^ uint32_t(d << 15)) + c
    f: uint32_t = (e ^ uint32_t(e >> 11)) + d
    return f[7:0] ^ f[15:8] ^ f[23:16] ^ f[31:24]


@hw_func
def tag(x: uint8_t) -> uint8_t:
    a: uint8_t = x + 7
    b: uint8_t = a ^ uint8_t(a >> 3)
    return b + 7


@hw_func
def choose(a: uint8_t, b: uint8_t, s: uint1_t) -> uint8_t:
    return a + 7 if s else b + 7


swept_mix = AUTO_PIPELINE(mix, start_latency=0, max_latency=6)
fixed_tag = AUTO_PIPELINE(tag, latency=2)
fsm_tag = AUTO_FSM(tag, max_latency=12)
area_choose = AUTO_COMB_AREA_OPT(choose)
delay_choose = AUTO_COMB_DELAY_OPT(choose)

# Re-elaboration must resize the paired explicit delay to the discovered
# hardware latency. Export both so the external fixture can check each cycle.
stages = swept_mix.latency
reference_depth = stages + 1


@MAIN(100.0)
def parity_auto():
    source: Reg[uint32_t] = 0
    salt: Reg[uint32_t] = 0x243f6a88
    result: Reg[uint8_t] = 0
    reference: Reg[uint1_t[reference_depth]]
    fixed: Reg[uint1_t] = 0
    area: Reg[uint1_t] = 0
    delay: Reg[uint1_t] = 0
    fsm: Reg[uint1_t] = 0

    drive_indicators(result, reference[reference_depth - 1], stages, fixed, area, delay, fsm)
    result = swept_mix(source, salt)
    for i in range(reference_depth - 1, 0, -1):
        reference[i] = reference[i - 1]
    reference[0] = source[3]
    fixed_value = fixed_tag(source[7:0])
    fixed = fixed_value[4]
    area_value = area_choose(source[7:0], source[9:2], source[1])
    delay_value = delay_choose(source[7:0], source[9:2], source[1])
    area = area_value[4]
    delay = delay_value[4]
    # The odd source increment makes this a request every 16 clocks,
    # leaving room for all 12 admitted FSM cycles and the output register.
    request: fsm_tag.in_stream_t
    request.data = source[7:0]
    request.valid = source[3:0] == 0
    response = fsm_tag(request)
    if response.valid:
        fsm_value = response.data
        fsm = fsm_value[4]
    source = source + 0x9e3779b9
    salt = salt + 0x6a09e667
