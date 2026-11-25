# pyright: reportInvalidTypeForm=none
"""Basys 3 timing probe for the compiled-in Anana glyph pipeline."""
from pypeline import *
from ram import RamConfig, make_ram, ram_vhdl_text
import fpgatool_board.basys3.part35t
import fpgatool_board.basys3.buttons as buttons
import fpgatool_board.basys3.leds as leds
import fpgatool_board.basys3.switches as switches
from fpga.demand_font36 import make_packed_reader
from fpga.demand_font36_image import pack_font
from fpga.font_v2 import load_font

_packed = pack_font(load_font())
_render = make_packed_reader(_packed)


def make_probe_rom(words):
    ports = ('r', 'r')
    reference, result_t = make_ram(uint36_t, 1024, ports=ports, read_latency=1, init=words)
    config = RamConfig('font36_probe_rom', uint36_t, 1024, ports, 1, 0, 0, words, False)
    body = ram_vhdl_text(config, handshake=False)
    body = body.replace('\nbegin\n', '\nattribute ram_style : string;\n'
                        'attribute ram_style of ram_mem : signal is "block";\nbegin\n', 1)
    # Hold both responses if the glyph pipeline stalls. make_ram's ordinary
    # valid is a response tag and does not disable the physical read.
    for port in range(2):
        old = f'ram_p{port}_en <= CLOCK_ENABLE(0);'
        assert body.count(old) == 1
        body = body.replace(old, f'ram_p{port}_en <= CLOCK_ENABLE(0) and p{port}.valid(0);')
    in_a, in_b = reference.p0_in_t, reference.p1_in_t

    @pipeline_latency(1)
    def rom(p0: in_a, p1: in_b) -> result_t:
        vhdl(body)

    return rom, in_a, in_b


# Leave the address space and table geometry identical to a writable payload.
_rom, _request_a, _request_b = make_probe_rom(_packed.words)
read_enable: Wire[uint1_t]
address_a: Wire[uint10_t]
address_b: Wire[uint10_t]
response_a: Wire[uint36_t]
response_b: Wire[uint36_t]


@MAIN(100.0)
def font36_memory():
    response = _rom(_request_a(addr=address_a, valid=read_enable),
                    _request_b(addr=address_b, valid=read_enable))
    response_a = response.p0.rd_data
    response_b = response.p1.rd_data


@MAIN(100.0)
def font36_timing():
    # Keep both map pages, dynamic coordinates, and backpressure in the route.
    # A diagnostic sequence runs continuously and mixes supported and missing
    # glyphs. It spans enough indices to exercise the full placement width.
    codepoint: Reg[uint24_t] = 0
    row: Reg[uint6_t] = 0
    next_row: uint6_t = row
    stall: Reg[uint1_t] = 0
    old_stall: uint1_t = stall
    boot: Reg[uint1_t] = 1
    restart: Reg[uint1_t] = 0
    launch: uint1_t = boot | restart
    glyph = _render(codepoint, response_a, response_b, next_row, uint12_t(0),
                    uint12_t(800), int13_t(0), launch, uint1_t(0), ~old_stall)
    address_a = glyph.font_address_a
    address_b = glyph.font_address_b
    read_enable = glyph.enable
    index: uint12_t = glyph.text_address
    low: uint8_t = uint8_t(index)
    codepoint = uint24_t(low)
    if index[8]:
        codepoint = uint24_t(0x2500) | uint24_t(low)
    elif index[9]:
        codepoint = uint24_t(0x1f600) | uint24_t(low)
    boot = 0
    restart = glyph.valid & (~old_stall) & (glyph.row.kind == 2)
    stall = buttons.BTNC
    if launch:
        row = concat(switches.SW5, switches.SW4, switches.SW3,
                     switches.SW2, switches.SW1, switches.SW0)
    # Observable results preserve the row width, pixels and placement data.
    digest: Reg[uint16_t] = 0
    shown: uint16_t = digest
    if glyph.valid & (~old_stall):
        digest = uint16_t(glyph.row.bits) ^ uint16_t(glyph.row.bits >> 16)
        digest = digest ^ uint16_t(glyph.row.origin) ^ uint16_t(glyph.row.width)
    leds.LD0 = shown[0]
    leds.LD1 = shown[1]
    leds.LD2 = shown[2]
    leds.LD3 = shown[3]
    leds.LD4 = shown[4]
    leds.LD5 = shown[5]
    leds.LD6 = shown[6]
    leds.LD7 = shown[7]
    leds.LD8 = shown[8]
    leds.LD9 = shown[9]
    leds.LD10 = shown[10]
    leds.LD11 = shown[11]
    leds.LD12 = shown[12]
    leds.LD13 = shown[13]
    leds.LD14 = shown[14]
    leds.LD15 = shown[15]
