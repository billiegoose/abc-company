# pyright: reportInvalidTypeForm=none
"""In-place 32-to-36-bit conversion for the two-page Anana Regular font layout."""
from pypeline import *
from hardware.font_v2.loader import font_v2_load_t
from hardware.font_v2.types import font_v2_config_t, packed_font_config_t


@hw_func
def supports_packed_font(parsed: font_v2_load_t) -> uint1_t:
    """Accept ordered, disjoint tables and the two encodings this reader uses."""
    cfg = parsed.config
    overlay: uint32_t = cfg.pages_a[0]
    direct: uint32_t = cfg.pages_a[1]
    direct_page: uint17_t = cfg.pages_b[1]
    map_base: uint10_t = direct[25:16]
    meta_end: uint11_t = uint11_t(cfg.metadata_base) + uint11_t(parsed.glyph_count)
    crop_words: uint7_t = (uint7_t(parsed.crop_count) + 1) >> 1
    crop_end: uint11_t = uint11_t(cfg.crop_base) + uint11_t(crop_words)
    row_words: uint13_t = (uint13_t(parsed.row_bytes) + 3) >> 2
    row_end: uint12_t = uint12_t(cfg.rows_base) + uint12_t(row_words)
    kern_end: uint11_t = uint11_t(cfg.kerning_base) + 128
    patterns_end: uint11_t = uint11_t(cfg.patterns_base) + uint11_t(parsed.pattern_count)
    # Only used when parsed.ready already certifies RFV2 bounds and counts.
    return (cfg.page_count == 2) & (overlay[15:0] == 0) & overlay[26] & (overlay[25:16] == cfg.patterns_base) & (
        direct[15:0] == 0x25) & (~direct[26]) & (direct_page[16:8] <= 15) & (
        parsed.pattern_count >= 256) & (meta_end <= uint11_t(cfg.crop_base)) & (
        crop_end <= uint11_t(cfg.rows_base)) & (row_end <= uint12_t(cfg.kerning_base)) & (
        kern_end <= uint11_t(cfg.patterns_base)) & (patterns_end <= uint11_t(map_base))


@struct
class repack_result_t(NamedTuple):
    read_enable: uint1_t
    read_address: uint10_t
    write_enable: uint1_t
    write_address: uint10_t
    write_data: uint36_t
    fallback_crop_high: uint3_t
    done: uint1_t
    error: uint1_t


@hw_func
def repack_font(parsed: font_v2_load_t, data: uint36_t, active: uint1_t,
                abort: uint1_t) -> repack_result_t:
    """Convert the validated payload following a synchronous port-B read.

    Port A writes. The UART renderer is parked. Read original descriptors
    for both maps before rewriting the metadata table.
    """
    # The same two request/wait steps serve map, descriptor and crop reads.
    phase: Reg[uint5_t] = 0
    table: Reg[uint2_t] = 0  # overlaid map, byte map, descriptors
    item: Reg[uint9_t] = 0
    lane: Reg[uint2_t] = 0
    source: Reg[uint32_t] = 0
    destination: Reg[uint10_t] = 0
    bytes_out: Reg[uint32_t] = 0
    glyph: Reg[uint8_t] = 0
    local: Reg[uint4_t] = 0
    descriptor: Reg[uint32_t] = 0
    crop: Reg[uint12_t] = 0
    crop_reserved: Reg[uint1_t] = 0
    bottom: Reg[uint7_t] = 0
    stored: Reg[uint7_t] = 0
    row_end: Reg[uint12_t] = 0
    fallback: Reg[uint3_t] = 0
    read_addr: Reg[uint10_t] = 0
    read_valid: Reg[uint1_t] = 0
    write_addr: Reg[uint10_t] = 0
    write_word: Reg[uint36_t] = 0
    write_valid: Reg[uint1_t] = 0
    state: uint5_t = phase
    enabled: uint1_t = active & (~abort)
    result = repack_result_t(read_enable=read_valid & enabled, read_address=read_addr,
        write_enable=write_valid & enabled, write_address=write_addr, write_data=write_word,
        fallback_crop_high=fallback, done=uint1_t(state == 12) & enabled,
        error=uint1_t(state == 13) & enabled)
    read_valid = 0
    write_valid = 0
    cfg = parsed.config
    if not enabled:
        phase = 0
        table = 0
        item = 0
        lane = 0
    elif state == 0:
        address: uint10_t = cfg.patterns_base + uint10_t(item)
        if table == 1:
            direct: uint32_t = cfg.pages_a[1]
            address = direct[25:16] + uint10_t(item)
        elif table == 2:
            address = cfg.metadata_base + uint10_t(item)
        destination = address
        read_addr = address
        read_valid = 1
        lane = 0
        bytes_out = 0
        phase = 1
    elif state == 1:
        # The registered request is sampled by BRAM on this edge.
        phase = 2
    elif state == 2:
        source = uint32_t(data)
        if table == 2:
            descriptor = uint32_t(data)
            phase = 6
        else:
            phase = 3
    elif state == 3:
        entry: uint8_t = source[28:21]
        page: uint17_t = cfg.pages_b[0]
        if table == 1:
            entry = uint8_t(source >> (uint5_t(lane) << 3))
            page = cfg.pages_b[1]
        glyph = 0
        local = 15
        if uint9_t(entry) < page[16:8]:
            glyph = page[7:0] + entry
            local = uint4_t(entry)
        phase = 4
    elif state == 4:
        read_addr = cfg.metadata_base + uint10_t(glyph)
        read_valid = 1
        phase = 5
    elif state == 5:
        phase = 14
    elif state == 14:
        descriptor = uint32_t(data)
        phase = 6
    elif state == 6:
        crop_id: uint5_t = descriptor[15:11]
        read_addr = cfg.crop_base + uint10_t(crop_id[4:1])
        read_valid = 1
        phase = 7
        if (uint6_t(crop_id) >= parsed.crop_count) | (descriptor[30:26] > 21):
            read_valid = 0
            phase = 13
    elif state == 7:
        phase = 8
    elif state == 8:
        packed: uint16_t = data[15:0]
        if descriptor[11]:
            packed = data[31:16]
        crop = packed[11:0]
        crop_reserved = packed[15:12] != 0
        phase = 15
    elif state == 15:
        height: uint6_t = crop[10:5]
        bottom = uint7_t(height) + uint7_t(crop[4:0])
        stored = uint7_t(height)
        if crop[11]:
            stored = (stored + 1) >> 1
        phase = 16
    elif state == 16:
        row_end = uint12_t(descriptor[10:0]) + uint12_t(stored)
        phase = 17
    elif state == 17:
        phase = 9
        if crop_reserved | (bottom > 32) | (row_end > parsed.row_bytes):
            phase = 13
    elif state == 9:
        if table == 1:
            byte: uint8_t = (uint8_t(crop[11:9]) << 4) | uint8_t(local)
            bytes_out = bytes_out | (uint32_t(byte) << (uint5_t(lane) << 3))
            if lane == 3:
                phase = 10
            else:
                lane = lane + 1
                phase = 3
        else:
            phase = 10
    elif state == 10:
        word: uint36_t = uint36_t(bytes_out)
        if table == 0:
            word = (uint36_t(crop[11:9]) << 29) | (uint36_t(glyph) << 21) | uint36_t(source[20:0])
        elif table == 2:
            word = (uint36_t(crop[8:0]) << 27) | (uint36_t(descriptor[31:16]) << 11) | uint36_t(descriptor[10:0])
            if item == 0:
                fallback = crop[11:9]
        write_addr = destination
        write_word = word
        write_valid = 1
        phase = 11
    elif state == 11:
        # The last write is sampled before done can be observed.
        next_item: uint9_t = item + 1
        item = next_item
        phase = 0
        if ((table == 0) & (next_item == 256)) | ((table == 1) & (next_item == 64)):
            item = 0
            table = table + 1
        elif (table == 2) & (next_item == parsed.glyph_count):
            phase = 12
    return result


@hw_func
def packed_config_fields(cfg: font_v2_config_t, fallback: uint3_t) -> packed_font_config_t:
    direct: uint32_t = cfg.pages_a[1]
    direct_page: uint17_t = cfg.pages_b[1]
    return packed_font_config_t(metadata_base=cfg.metadata_base, rows_base=cfg.rows_base,
        kerning_base=cfg.kerning_base, patterns_base=cfg.patterns_base,
        direct_map_base=direct[25:16], direct_first=direct_page[7:0],
        fallback_crop_high=fallback, spacing=cfg.spacing)
