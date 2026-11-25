# pyright: reportInvalidTypeForm=none
"""Hash the placement fields as a validated, packed-compatible RFV2 file loads."""
from pypeline import *
from hardware.font_v2.loader import font_v2_load_t
from fpga.demand_layout import LAYOUT_SEED, LAYOUT_STEP


@hw_func
def layout_step_hw(old: uint32_t, word: uint32_t) -> uint32_t:
    rotated: uint32_t = (old << 5) | (old >> 27)
    return (rotated ^ word) + uint32_t(LAYOUT_STEP)


@hw_func
def demand_layout_signature(parsed: font_v2_load_t, reset: uint1_t) -> uint32_t:
    layout: Reg[uint32_t] = LAYOUT_SEED
    accepted: Reg[uint1_t] = 0
    addr: Reg[uint11_t] = 0
    data: Reg[uint32_t] = 0
    kind: Reg[uint3_t] = 0
    selected: Reg[uint32_t] = 0
    selected_valid: Reg[uint1_t] = 0
    cfg = parsed.config
    direct: uint32_t = cfg.pages_a[1]
    page0: uint17_t = cfg.pages_b[0]
    page1: uint17_t = cfg.pages_b[1]
    address: uint11_t = addr
    word: uint32_t = data
    tag: uint3_t = kind
    word_valid: uint1_t = accepted
    accepted = parsed.write_enable
    addr = uint11_t(parsed.write_address)
    data = parsed.write_data
    kind = 0
    if word_valid:
        if (address >= uint11_t(cfg.metadata_base)) & (address < uint11_t(cfg.metadata_base)+uint11_t(parsed.glyph_count)):
            kind = 1
        elif (address >= uint11_t(cfg.kerning_base)) & (address < uint11_t(cfg.kerning_base)+128):
            kind = 2
        elif (address >= uint11_t(cfg.patterns_base)) & (address < uint11_t(cfg.patterns_base)+256):
            kind = 3
        elif (address >= uint11_t(direct[25:16])) & (address < uint11_t(direct[25:16])+64):
            kind = 4
    # Carry the classified word across the address-selection boundary.
    incoming: Reg[uint32_t] = 0
    old_incoming: uint32_t = incoming
    incoming = word
    item: uint32_t = old_incoming
    if tag == 1:
        item = uint32_t(old_incoming[30:16])
    elif tag == 3:
        idx: uint8_t = old_incoming[28:21]
        item = 0
        if uint9_t(idx) < page0[16:8]:
            item = uint32_t(page0[7:0]+idx)
    elif tag == 4:
        item = 0
        for i in range(4):
            idx: uint8_t = uint8_t(old_incoming >> (i*8))
            if uint9_t(idx) < page1[16:8]:
                item = item | (uint32_t(page1[7:0]+idx) << (i*8))
    saved_layout: uint32_t = layout
    old_selected: uint32_t = selected
    old_valid: uint1_t = selected_valid
    selected = item
    selected_valid = tag != 0
    if old_valid:
        layout = layout_step_hw(saved_layout, old_selected)
    # The format leaves unused words after its tables. Drain the selection
    # pipeline before the file client reads the result, including at word 1023.
    if reset:
        layout = LAYOUT_SEED
        accepted = 0
        kind = 0
        selected_valid = 0
    return saved_layout
