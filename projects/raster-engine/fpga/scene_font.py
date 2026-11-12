# pyright: reportInvalidTypeForm=none
"""Font-v2 lane adapter. One glyph row every three clocks, nine-clock latency.

The scene already owns placement/kerning; this adapter uses the reusable v2
memory and crop/mirror stage without the streaming reader's text/layout FSM.
Port A reads metadata/crops; port B reads row IDs/patterns. Upload writes are
exclusive with rendering, as required by the font-v2 integration guide.
"""
from pypeline import *
from hardware.font_v2.memory import make_font_v2_rom
from hardware.font_v2.loader import font_v2_load_t
from hardware.font_v2.types import font_v2_config_t
from hardware.font_v2.row_address import (prepare_row_address, finish_row_address,
    row_address_input_t, row_address_stage_t)


@struct
class font_result_t(NamedTuple):
    valid: uint1_t
    bits: uint21_t


def font_config(image):
    h = image.header
    return font_v2_config_t(metadata_base=h[5], crop_base=h[6], rows_base=h[7],
        kerning_base=h[8], patterns_base=h[9], spacing=h[14], page_count=h[15],
        pages_a=list(h[24:40:2]), pages_b=list(h[25:40:2]))


def make_scene_font(image=None):
    ram = make_font_v2_rom(None if image is None else image.payload)

    @hw_func
    def read(load: font_v2_load_t, address: uint13_t, valid: uint1_t) -> font_result_t:
        pending: Reg[uint9_t] = 0
        crop_address: Reg[uint10_t] = 0
        crop_select: Reg[uint1_t] = 0
        base: Reg[uint11_t] = 0
        bank: Reg[uint1_t] = 0
        y: Reg[uint5_t] = 0
        meta_y: Reg[uint5_t] = 0
        meta_width: Reg[uint5_t] = 0
        row_width: Reg[uint5_t] = 0
        pattern_width: Reg[uint5_t] = 0
        selected_crop: Reg[uint16_t] = 0
        selected_y: Reg[uint5_t] = 0
        selected_base: Reg[uint11_t] = 0
        selected_bank: Reg[uint1_t] = 0
        selected_width: Reg[uint5_t] = 0
        prepared: Reg[row_address_stage_t]
        row_bank: Reg[uint1_t] = 0
        byte_select: Reg[uint2_t] = 0
        row_ink: Reg[uint1_t] = 0
        row_address: Reg[uint10_t] = 0
        pattern_address: Reg[uint10_t] = 0
        pattern_ink: Reg[uint1_t] = 0
        stages: uint9_t = pending
        saved_y: uint5_t = y
        # Snapshot before any conditional assignment: Pypeline forwards new
        # Reg values within a call, even across distinct stage conditions.
        old_crop_select: uint1_t = crop_select
        old_base: uint11_t = base
        old_bank: uint1_t = bank
        old_meta_y: uint5_t = meta_y
        old_meta_width: uint5_t = meta_width
        old_selected_crop: uint16_t = selected_crop
        old_selected_y: uint5_t = selected_y
        old_selected_base: uint11_t = selected_base
        old_selected_bank: uint1_t = selected_bank
        old_selected_width: uint5_t = selected_width
        old_byte_select: uint2_t = byte_select
        old_row_ink: uint1_t = row_ink
        old_row_bank: uint1_t = row_bank
        old_row_width: uint5_t = row_width
        a: uint10_t = load.config.metadata_base + uint10_t(address[12:5])
        if stages[1]:
            a = crop_address
        if load.write_enable:
            a = load.write_address
        row = finish_row_address(prepared)
        b: uint10_t = row_address
        if stages[7]:
            b = pattern_address
        result = ram(ram.p0_in_t(addr=a, wr_data=load.write_data, wr_en=load.write_enable,
                                valid=(load.ready & (valid | stages[1])) | load.write_enable),
                     ram.p1_in_t(addr=b, valid=load.ready & (stages[5] | stages[7])))
        bits: uint21_t = 0
        for column in range(21):
            bits = bits | (uint21_t(result.p1.rd_data[column] & (column < pattern_width)) << column)
        if not pattern_ink:
            bits = 0
        output_valid: uint1_t = stages[8] & load.ready
        if stages[0]:
            descriptor: uint32_t = result.p0.rd_data
            crop_address = load.config.crop_base + uint10_t(descriptor[15:12])
            crop_select = descriptor[11]
            base = descriptor[10:0]
            bank = descriptor[31]
            meta_y = saved_y
            meta_width = descriptor[30:26]
        if stages[2]:
            selected_crop = uint16_t(result.p0.rd_data)
            if old_crop_select:
                selected_crop = result.p0.rd_data[31:16]
            selected_y = old_meta_y
            selected_base = old_base
            selected_bank = old_bank
            selected_width = old_meta_width
        if stages[3]:
            prepared = prepare_row_address(row_address_input_t(crop_word=uint32_t(old_selected_crop),
                crop_select=0, y=uint6_t(old_selected_y), glyph_base=old_selected_base,
                rows_base=load.config.rows_base))
            row_bank = old_selected_bank
            row_width = old_selected_width
        if stages[4]:
            # Cut the address adder before the shared RAM port mux/BRAM setup.
            # Keep byte selection and ink aligned with this new read stage.
            row_address = row.address
            byte_select = row.byte_select
            row_ink = row.ink
        if stages[6]:
            row_id: uint8_t = uint8_t(result.p1.rd_data >> (uint5_t(old_byte_select) << 3))
            pattern_address = load.config.patterns_base + (uint10_t(old_row_bank) << 8) + uint10_t(row_id)
            pattern_ink = old_row_ink
            pattern_width = old_row_width
        if valid:
            y = address[4:0]
        pending = (pending << 1) | uint9_t(valid)
        if not load.ready:
            pending = 0
        return font_result_t(valid=output_valid, bits=bits)
    return read
