# pyright: reportInvalidTypeForm=none
"""Raster's persistent asset memories and their renderer request interfaces."""
from pypeline import *
from ram import make_ram
from hardware.ram_ownership import make_clock_owned_ram
from hardware.dual_clock_ram import make_dual_clock_ram
from hardware.font_v2.loader import font_v2_load_t
from hardware.font_v2.memory import make_font_v2_rom
from hardware.font_v2.repack import repack_result_t
from fpga.demand_loader import demand_load_t, uint72_t
from fpga.demand_words import make_words64, make_words72, words64_t, words72_t, _mix_byte

edge_address: AsyncWire[uint9_t]
edge_enable: AsyncWire[uint1_t]
edge_data: AsyncWire[uint64_t]
edge_valid: AsyncWire[uint1_t]
text_address: AsyncWire[uint6_t]
text_enable: AsyncWire[uint1_t]
text_data: AsyncWire[uint72_t]
text_valid: AsyncWire[uint1_t]
palette_address: AsyncWire[uint6_t]
palette_data: AsyncWire[uint12_t]
_palette_types, _palette_out_t = make_ram(uint12_t, 64, ports=('w', 'r'), read_latency=1)
_palette_in0 = _palette_types.p0_in_t
_palette_in1 = _palette_types.p1_in_t
_palette_out0 = _palette_types.p0_out_t
_palette_out1 = _palette_types.p1_out_t


@hw_func
def read_edges(write_address: uint9_t, write_data: uint64_t, write_enable: uint1_t,
               read_address: uint9_t, read_enable: uint1_t) -> words64_t:
    edge_address = read_address
    edge_enable = read_enable
    return words64_t(valid=edge_valid, data=edge_data)


@hw_func
def read_texts(write_address: uint6_t, write_data: uint72_t, write_enable: uint1_t,
               read_address: uint6_t, read_enable: uint1_t) -> words72_t:
    text_address = read_address
    text_enable = read_enable
    return words72_t(valid=text_valid, data=text_data)


@hw_func
def read_palette(p0: _palette_in0, p1: _palette_in1) -> _palette_out_t:
    palette_address = p1.addr
    return _palette_out_t(p0=_palette_out0(addr=0, wr_data=0, wr_en=0, valid=0),
        p1=_palette_out1(addr=0, valid=1, rd_data=palette_data))


read_palette.p0_in_t = _palette_in0
read_palette.p1_in_t = _palette_in1


@hw_func
def publish_responses(edges: words64_t, texts: words72_t, color: uint12_t):
    # Either backend instantiates this wire writer exactly once. Keep the
    # global bindings here so the inactive backend introduces no extra writer.
    edge_data = edges.data
    edge_valid = edges.valid
    text_data = texts.data
    text_valid = texts.valid
    palette_data = color


_e0 = make_clock_owned_ram(uint8_t, 512, ports=('w', 'r'))
_e1 = make_clock_owned_ram(uint8_t, 512, ports=('w', 'r'))
_e2 = make_clock_owned_ram(uint8_t, 512, ports=('w', 'r'))
_e3 = make_clock_owned_ram(uint8_t, 512, ports=('w', 'r'))
_e4 = make_clock_owned_ram(uint8_t, 512, ports=('w', 'r'))
_e5 = make_clock_owned_ram(uint8_t, 512, ports=('w', 'r'))
_e6 = make_clock_owned_ram(uint8_t, 512, ports=('w', 'r'))
_e7 = make_clock_owned_ram(uint8_t, 512, ports=('w', 'r'))
_t0 = make_clock_owned_ram(uint8_t, 64, ports=('w', 'r'))
_t1 = make_clock_owned_ram(uint8_t, 64, ports=('w', 'r'))
_t2 = make_clock_owned_ram(uint8_t, 64, ports=('w', 'r'))
_t3 = make_clock_owned_ram(uint8_t, 64, ports=('w', 'r'))
_t4 = make_clock_owned_ram(uint8_t, 64, ports=('w', 'r'))
_t5 = make_clock_owned_ram(uint8_t, 64, ports=('w', 'r'))
_t6 = make_clock_owned_ram(uint8_t, 64, ports=('w', 'r'))
_t7 = make_clock_owned_ram(uint8_t, 64, ports=('w', 'r'))
_t8 = make_clock_owned_ram(uint8_t, 64, ports=('w', 'r'))
_c0 = make_clock_owned_ram(uint8_t, 4096, ports=('w', 'r'))
_c1 = make_clock_owned_ram(uint8_t, 4096, ports=('w', 'r'))
_c2 = make_clock_owned_ram(uint8_t, 4096, ports=('w', 'r'))
_font = make_clock_owned_ram(uint36_t, 1024, block=True)
_palette = make_clock_owned_ram(uint12_t, 64, ports=('w', 'r'))


@struct
class memory_ports_t(NamedTuple):
    font_a: uint36_t
    font_b: uint36_t
    codepoints: uint24_t


@hw_func
def service(memory_clock: uint1_t, selected: uint1_t,
            computer_grant: uint1_t, display_grant: uint1_t,
            font: font_v2_load_t, scene: demand_load_t,
            font_a: uint10_t, font_b: uint10_t, cp_address: uint12_t,
            display_enable: uint1_t, packing: repack_result_t, font_enable: uint1_t) -> memory_ports_t:
    e0 = _e0(memory_clock, selected, computer_grant, display_grant,
        _e0.p0_in_t(addr=uint9_t(scene.index), wr_data=uint8_t(scene.data >> 0), wr_en=scene.edge_write, valid=scene.edge_write),
        _e0.p1_in_t(addr=0, valid=0),
        _e0.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _e0.p1_in_t(addr=edge_address, valid=edge_enable))
    e1 = _e1(memory_clock, selected, computer_grant, display_grant,
        _e1.p0_in_t(addr=uint9_t(scene.index), wr_data=uint8_t(scene.data >> 8), wr_en=scene.edge_write, valid=scene.edge_write),
        _e1.p1_in_t(addr=0, valid=0),
        _e1.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _e1.p1_in_t(addr=edge_address, valid=edge_enable))
    e2 = _e2(memory_clock, selected, computer_grant, display_grant,
        _e2.p0_in_t(addr=uint9_t(scene.index), wr_data=uint8_t(scene.data >> 16), wr_en=scene.edge_write, valid=scene.edge_write),
        _e2.p1_in_t(addr=0, valid=0),
        _e2.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _e2.p1_in_t(addr=edge_address, valid=edge_enable))
    e3 = _e3(memory_clock, selected, computer_grant, display_grant,
        _e3.p0_in_t(addr=uint9_t(scene.index), wr_data=uint8_t(scene.data >> 24), wr_en=scene.edge_write, valid=scene.edge_write),
        _e3.p1_in_t(addr=0, valid=0),
        _e3.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _e3.p1_in_t(addr=edge_address, valid=edge_enable))
    e4 = _e4(memory_clock, selected, computer_grant, display_grant,
        _e4.p0_in_t(addr=uint9_t(scene.index), wr_data=uint8_t(scene.data >> 32), wr_en=scene.edge_write, valid=scene.edge_write),
        _e4.p1_in_t(addr=0, valid=0),
        _e4.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _e4.p1_in_t(addr=edge_address, valid=edge_enable))
    e5 = _e5(memory_clock, selected, computer_grant, display_grant,
        _e5.p0_in_t(addr=uint9_t(scene.index), wr_data=uint8_t(scene.data >> 40), wr_en=scene.edge_write, valid=scene.edge_write),
        _e5.p1_in_t(addr=0, valid=0),
        _e5.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _e5.p1_in_t(addr=edge_address, valid=edge_enable))
    e6 = _e6(memory_clock, selected, computer_grant, display_grant,
        _e6.p0_in_t(addr=uint9_t(scene.index), wr_data=uint8_t(scene.data >> 48), wr_en=scene.edge_write, valid=scene.edge_write),
        _e6.p1_in_t(addr=0, valid=0),
        _e6.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _e6.p1_in_t(addr=edge_address, valid=edge_enable))
    e7 = _e7(memory_clock, selected, computer_grant, display_grant,
        _e7.p0_in_t(addr=uint9_t(scene.index), wr_data=uint8_t(scene.data >> 56), wr_en=scene.edge_write, valid=scene.edge_write),
        _e7.p1_in_t(addr=0, valid=0),
        _e7.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _e7.p1_in_t(addr=edge_address, valid=edge_enable))
    t0 = _t0(memory_clock, selected, computer_grant, display_grant,
        _t0.p0_in_t(addr=uint6_t(scene.index), wr_data=uint8_t(scene.data >> 0), wr_en=scene.text_write, valid=scene.text_write),
        _t0.p1_in_t(addr=0, valid=0),
        _t0.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _t0.p1_in_t(addr=text_address, valid=text_enable))
    t1 = _t1(memory_clock, selected, computer_grant, display_grant,
        _t1.p0_in_t(addr=uint6_t(scene.index), wr_data=uint8_t(scene.data >> 8), wr_en=scene.text_write, valid=scene.text_write),
        _t1.p1_in_t(addr=0, valid=0),
        _t1.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _t1.p1_in_t(addr=text_address, valid=text_enable))
    t2 = _t2(memory_clock, selected, computer_grant, display_grant,
        _t2.p0_in_t(addr=uint6_t(scene.index), wr_data=uint8_t(scene.data >> 16), wr_en=scene.text_write, valid=scene.text_write),
        _t2.p1_in_t(addr=0, valid=0),
        _t2.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _t2.p1_in_t(addr=text_address, valid=text_enable))
    t3 = _t3(memory_clock, selected, computer_grant, display_grant,
        _t3.p0_in_t(addr=uint6_t(scene.index), wr_data=uint8_t(scene.data >> 24), wr_en=scene.text_write, valid=scene.text_write),
        _t3.p1_in_t(addr=0, valid=0),
        _t3.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _t3.p1_in_t(addr=text_address, valid=text_enable))
    t4 = _t4(memory_clock, selected, computer_grant, display_grant,
        _t4.p0_in_t(addr=uint6_t(scene.index), wr_data=uint8_t(scene.data >> 32), wr_en=scene.text_write, valid=scene.text_write),
        _t4.p1_in_t(addr=0, valid=0),
        _t4.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _t4.p1_in_t(addr=text_address, valid=text_enable))
    t5 = _t5(memory_clock, selected, computer_grant, display_grant,
        _t5.p0_in_t(addr=uint6_t(scene.index), wr_data=uint8_t(scene.data >> 40), wr_en=scene.text_write, valid=scene.text_write),
        _t5.p1_in_t(addr=0, valid=0),
        _t5.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _t5.p1_in_t(addr=text_address, valid=text_enable))
    t6 = _t6(memory_clock, selected, computer_grant, display_grant,
        _t6.p0_in_t(addr=uint6_t(scene.index), wr_data=uint8_t(scene.data >> 48), wr_en=scene.text_write, valid=scene.text_write),
        _t6.p1_in_t(addr=0, valid=0),
        _t6.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _t6.p1_in_t(addr=text_address, valid=text_enable))
    t7 = _t7(memory_clock, selected, computer_grant, display_grant,
        _t7.p0_in_t(addr=uint6_t(scene.index), wr_data=uint8_t(scene.data >> 56), wr_en=scene.text_write, valid=scene.text_write),
        _t7.p1_in_t(addr=0, valid=0),
        _t7.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _t7.p1_in_t(addr=text_address, valid=text_enable))
    t8 = _t8(memory_clock, selected, computer_grant, display_grant,
        _t8.p0_in_t(addr=uint6_t(scene.index), wr_data=uint8_t(scene.data >> 64), wr_en=scene.text_write, valid=scene.text_write),
        _t8.p1_in_t(addr=0, valid=0),
        _t8.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _t8.p1_in_t(addr=text_address, valid=text_enable))
    c0 = _c0(memory_clock, selected, computer_grant, display_grant,
        _c0.p0_in_t(addr=scene.index, wr_data=uint8_t(scene.data >> 0), wr_en=scene.codepoint_write, valid=scene.codepoint_write),
        _c0.p1_in_t(addr=0, valid=0),
        _c0.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _c0.p1_in_t(addr=cp_address, valid=display_enable))
    c1 = _c1(memory_clock, selected, computer_grant, display_grant,
        _c1.p0_in_t(addr=scene.index, wr_data=uint8_t(scene.data >> 8), wr_en=scene.codepoint_write, valid=scene.codepoint_write),
        _c1.p1_in_t(addr=0, valid=0),
        _c1.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _c1.p1_in_t(addr=cp_address, valid=display_enable))
    c2 = _c2(memory_clock, selected, computer_grant, display_grant,
        _c2.p0_in_t(addr=scene.index, wr_data=uint8_t(scene.data >> 16), wr_en=scene.codepoint_write, valid=scene.codepoint_write),
        _c2.p1_in_t(addr=0, valid=0),
        _c2.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _c2.p1_in_t(addr=cp_address, valid=display_enable))
    edge_word: uint64_t = (uint64_t(e0.p1.rd_data) << 0) | (uint64_t(e1.p1.rd_data) << 8) | (uint64_t(e2.p1.rd_data) << 16) | (uint64_t(e3.p1.rd_data) << 24) | (uint64_t(e4.p1.rd_data) << 32) | (uint64_t(e5.p1.rd_data) << 40) | (uint64_t(e6.p1.rd_data) << 48) | (uint64_t(e7.p1.rd_data) << 56)
    text_word: uint72_t = (uint72_t(t0.p1.rd_data) << 0) | (uint72_t(t1.p1.rd_data) << 8) | (uint72_t(t2.p1.rd_data) << 16) | (uint72_t(t3.p1.rd_data) << 24) | (uint72_t(t4.p1.rd_data) << 32) | (uint72_t(t5.p1.rd_data) << 40) | (uint72_t(t6.p1.rd_data) << 48) | (uint72_t(t7.p1.rd_data) << 56) | (uint72_t(t8.p1.rd_data) << 64)
    font_write: uint1_t = font.write_enable | packing.write_enable
    font_address: uint10_t = font.write_address
    font_word: uint36_t = uint36_t(font.write_data)
    if packing.write_enable:
        font_address = packing.write_address
        font_word = packing.write_data
    font_result = _font(memory_clock, selected, computer_grant, display_grant,
        _font.p0_in_t(addr=font_address, wr_data=font_word, wr_en=font_write, valid=font_write),
        _font.p1_in_t(addr=packing.read_address, valid=packing.read_enable),
        _font.p0_in_t(addr=font_a, wr_data=0, wr_en=0, valid=font_enable),
        _font.p1_in_t(addr=font_b, valid=font_enable))
    color = _palette(memory_clock, selected, computer_grant, display_grant,
        _palette.p0_in_t(addr=uint6_t(scene.index), wr_data=uint12_t(scene.data),
            wr_en=scene.palette_write, valid=scene.palette_write),
        _palette.p1_in_t(addr=0, valid=0),
        _palette.p0_in_t(addr=0, wr_data=0, wr_en=0, valid=0),
        _palette.p1_in_t(addr=palette_address, valid=display_enable))
    publish_responses(words64_t(valid=e0.p1.valid, data=edge_word),
        words72_t(valid=t0.p1.valid, data=text_word), color.p1.rd_data)
    return memory_ports_t(font_a=uint36_t(font_result.p0.rd_data), font_b=uint36_t(font_result.p1.rd_data),
        codepoints=uint24_t(c0.p1.rd_data) | (uint24_t(c1.p1.rd_data) << 8) | (uint24_t(c2.p1.rd_data) << 16))


_split_edges = make_words64(512)
_split_text = make_words72(64)
_split_c0, _ = make_ram(uint8_t, 4096, ports=('w', 'r'), read_latency=1)
_split_c1, _ = make_ram(uint8_t, 4096, ports=('w', 'r'), read_latency=1)
_split_c2, _ = make_ram(uint8_t, 4096, ports=('w', 'r'), read_latency=1)
_split_font = make_font_v2_rom()
_split_packed_font = make_font_v2_rom(packed=True)
_split_palette, _ = make_dual_clock_ram(uint12_t, 64)


@hw_func
def service_split(pixel_clock: uint1_t, computer_grant: uint1_t,
                  render_enable: uint1_t, palette_enable: uint1_t,
                  font: font_v2_load_t, scene: demand_load_t,
                  font_a: uint10_t, font_b: uint10_t, cp_address: uint12_t) -> memory_ports_t:
    """Service the CPU-side loader and producer, with a VGA-clock palette read.

    Call in the CPU domain. Only palette_address and palette_enable belong to
    the pixel domain. The caller stops palette reads before granting writes.
    """
    edges = _split_edges(uint9_t(scene.index), uint64_t(scene.data),
        scene.edge_write & computer_grant, edge_address, edge_enable & render_enable)
    texts = _split_text(uint6_t(scene.index), scene.data,
        scene.text_write & computer_grant, text_address, text_enable & render_enable)

    cp_write: uint1_t = scene.codepoint_write & computer_grant
    c0 = _split_c0(_split_c0.p0_in_t(addr=scene.index, wr_data=_mix_byte(uint8_t(scene.data)),
        wr_en=cp_write, valid=cp_write), _split_c0.p1_in_t(addr=cp_address, valid=render_enable))
    c1 = _split_c1(_split_c1.p0_in_t(addr=scene.index, wr_data=_mix_byte(uint8_t(scene.data >> 8)),
        wr_en=cp_write, valid=cp_write), _split_c1.p1_in_t(addr=cp_address, valid=render_enable))
    c2 = _split_c2(_split_c2.p0_in_t(addr=scene.index, wr_data=_mix_byte(uint8_t(scene.data >> 16)),
        wr_en=cp_write, valid=cp_write), _split_c2.p1_in_t(addr=cp_address, valid=render_enable))

    font_write: uint1_t = font.write_enable & computer_grant
    port_a_address: uint10_t = font_a
    if font_write:
        port_a_address = font.write_address
    font_result = _split_font(_split_font.p0_in_t(addr=port_a_address, wr_data=font.write_data,
        wr_en=font_write, valid=font_write | render_enable),
        _split_font.p1_in_t(addr=font_b, valid=render_enable))

    palette_write: uint1_t = scene.palette_write & computer_grant
    color = _split_palette(pixel_clock,
        _split_palette.p0_in_t(addr=uint6_t(scene.index), wr_data=uint12_t(scene.data),
            wr_en=palette_write, valid=palette_write),
        _split_palette.p1_in_t(addr=palette_address, valid=palette_enable))
    publish_responses(edges, texts, color.p1.rd_data)
    return memory_ports_t(font_a=uint36_t(font_result.p0.rd_data), font_b=uint36_t(font_result.p1.rd_data),
        codepoints=uint24_t(_mix_byte(c0.p1.rd_data)) | (uint24_t(_mix_byte(c1.p1.rd_data)) << 8) | (uint24_t(_mix_byte(c2.p1.rd_data)) << 16))


@hw_func
def service_split_packed(pixel_clock: uint1_t, computer_grant: uint1_t,
                  render_enable: uint1_t, palette_enable: uint1_t,
                  font: font_v2_load_t, scene: demand_load_t,
                  font_a: uint10_t, font_b: uint10_t, cp_address: uint12_t,
                  font_enable: uint1_t, packing: repack_result_t) -> memory_ports_t:
    """Service packed RD03 and in-place font repacking, with VGA-clock palette.

    Call in the CPU domain. Only palette_address and palette_enable belong to
    the pixel domain. The caller stops palette reads before granting writes.
    """
    edges = _split_edges(uint9_t(scene.index), uint64_t(scene.data),
        scene.edge_write & computer_grant, edge_address, edge_enable & render_enable)
    texts = _split_text(uint6_t(scene.index), scene.data,
        scene.text_write & computer_grant, text_address, text_enable & render_enable)

    cp_write: uint1_t = scene.codepoint_write & computer_grant
    c0 = _split_c0(_split_c0.p0_in_t(addr=scene.index, wr_data=_mix_byte(uint8_t(scene.data)),
        wr_en=cp_write, valid=cp_write), _split_c0.p1_in_t(addr=cp_address, valid=render_enable))
    c1 = _split_c1(_split_c1.p0_in_t(addr=scene.index, wr_data=_mix_byte(uint8_t(scene.data >> 8)),
        wr_en=cp_write, valid=cp_write), _split_c1.p1_in_t(addr=cp_address, valid=render_enable))
    c2 = _split_c2(_split_c2.p0_in_t(addr=scene.index, wr_data=_mix_byte(uint8_t(scene.data >> 16)),
        wr_en=cp_write, valid=cp_write), _split_c2.p1_in_t(addr=cp_address, valid=render_enable))

    font_write: uint1_t = (font.write_enable | packing.write_enable) & computer_grant
    port_a_address: uint10_t = font_a
    font_word: uint36_t = uint36_t(font.write_data)
    if font_write:
        port_a_address = font.write_address
    if packing.write_enable:
        port_a_address = packing.write_address
        font_word = packing.write_data
    read_packing: uint1_t = packing.read_enable & computer_grant
    port_b_address: uint10_t = font_b
    if read_packing:
        port_b_address = packing.read_address
    font_read: uint1_t = render_enable & font_enable
    font_result = _split_packed_font(_split_packed_font.p0_in_t(
        addr=port_a_address, wr_data=font_word,
        wr_en=font_write, valid=font_write | font_read),
        _split_packed_font.p1_in_t(addr=port_b_address, valid=read_packing | font_read))

    palette_write: uint1_t = scene.palette_write & computer_grant
    color = _split_palette(pixel_clock,
        _split_palette.p0_in_t(addr=uint6_t(scene.index), wr_data=uint12_t(scene.data),
            wr_en=palette_write, valid=palette_write),
        _split_palette.p1_in_t(addr=palette_address, valid=palette_enable))
    publish_responses(edges, texts, color.p1.rd_data)
    return memory_ports_t(font_a=uint36_t(font_result.p0.rd_data), font_b=uint36_t(font_result.p1.rd_data),
        codepoints=uint24_t(_mix_byte(c0.p1.rd_data)) | (uint24_t(_mix_byte(c1.p1.rd_data)) << 8) | (uint24_t(_mix_byte(c2.p1.rd_data)) << 16))
