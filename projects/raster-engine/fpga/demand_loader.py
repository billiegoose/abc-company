# pyright: reportInvalidTypeForm=none
"""Ordered RD03 byte decoder, used for both preflight and RAM copy.

The file client gates all writes during preflight. Ready follows checksum,
record validation and write-pipeline drain; malformed replacement assets never
become executable. Each decoded word ends at a register before validation.
"""
from pypeline import *
from fpga.demand_compile import MAGIC, CODEPOINTS_OFFSET
from fpga.rounded_format import MAGIC as ROUNDED_MAGIC, CURVES_OFFSET, MAX_LENGTH, RDC2_CODEPOINTS_OFFSET
from fpga.demand_curve_layout import RDC2_CURVES

RDC2_MAGIC = int.from_bytes(b'RDC2', 'little')
RDC2_MAX_LENGTH = RDC2_CODEPOINTS_OFFSET + 4*4095
RDC2_MAX_DELTA = RDC2_CURVES.max_left_step
RDC2_SQUARE_WORDS = RDC2_CURVES.pair_words

uint72_t = make_uint_t(72)


@struct
class demand_load_t(NamedTuple):
    ready: uint1_t
    error: uint1_t
    palette_write: uint1_t
    edge_write: uint1_t
    text_write: uint1_t
    codepoint_write: uint1_t
    index: uint12_t
    data: uint72_t
    edge_count: uint10_t
    text_count: uint7_t
    codepoint_count: uint12_t
    font_layout: uint32_t = 0
    curve_write: uint1_t = 0


@hw_func
def consume_scene_byte(data: uint8_t, valid: uint1_t, io_error: uint1_t,
                       reset: uint1_t, length: uint16_t, rounded: uint1_t = 0,
                       rdc2: uint1_t = 0) -> demand_load_t:
    received: Reg[uint16_t] = 0
    raw_byte: Reg[uint8_t] = 0
    raw_valid: Reg[uint1_t] = 0
    raw_position: Reg[uint16_t] = 0
    assembled: Reg[uint72_t] = 0
    part: Reg[uint4_t] = 0
    source_index: Reg[uint7_t] = 0
    record: Reg[uint72_t] = 0
    record_kind: Reg[uint3_t] = 0
    record_index: Reg[uint12_t] = 0
    record_valid: Reg[uint1_t] = 0
    nodes: Reg[uint8_t] = 0
    edges: Reg[uint10_t] = 0
    texts: Reg[uint7_t] = 0
    codepoints: Reg[uint12_t] = 0
    expected: Reg[uint32_t] = 0
    layout: Reg[uint32_t] = 0
    checksum: Reg[uint32_t] = 0
    expected_payload: Reg[uint32_t] = 0
    previous_x: Reg[uint11_t] = 0
    previous_top: Reg[uint11_t] = 0
    previous_key: Reg[uint56_t] = 0
    previous_layer: Reg[uint6_t] = 0
    finishing: Reg[uint3_t] = 0
    ready: Reg[uint1_t] = 0
    error: Reg[uint1_t] = 0
    word: uint72_t = record
    index: uint12_t = record_index
    kind: uint3_t = record_kind
    word_valid: uint1_t = record_valid
    position: uint16_t = raw_position
    byte: uint8_t = raw_byte
    byte_valid: uint1_t = raw_valid
    old_received: uint16_t = received
    old_finishing: uint3_t = finishing
    old_checksum: uint32_t = checksum
    payload_target: uint32_t = expected_payload
    expected_payload = expected - layout
    cp_offset: uint16_t = CODEPOINTS_OFFSET
    max_length: uint16_t = 21756
    magic: uint32_t = MAGIC
    max_delta: uint8_t = 3
    square_words: uint12_t = 64
    if rounded:
        expected_payload = expected - layout - uint32_t(edges) - uint32_t(texts) - uint32_t(codepoints)
        cp_offset = CURVES_OFFSET + 1024
        max_length = MAX_LENGTH
        magic = ROUNDED_MAGIC
        if rdc2:
            cp_offset = RDC2_CODEPOINTS_OFFSET
            max_length = RDC2_MAX_LENGTH
            magic = RDC2_MAGIC
            max_delta = RDC2_MAX_DELTA
            square_words = RDC2_SQUARE_WORDS
    old_error: uint1_t = error
    old_ready: uint1_t = ready
    palette_write: uint1_t = 0
    edge_write: uint1_t = 0
    text_write: uint1_t = 0
    codepoint_write: uint1_t = 0
    curve_write: uint1_t = 0
    record_valid = 0
    if word_valid:
        if kind == 0:
            value: uint32_t = uint32_t(word)
            if index == 0:
                if value != magic:
                    error = 1
            elif index == 1:
                if value != (1920 | (1080 << 16)):
                    error = 1
            elif index == 2:
                nodes = uint8_t(value)
                if (value > 255) | (rounded & (value != 0)):
                    error = 1
            elif index == 3:
                edges = uint10_t(value)
                if rounded:
                    if (value > 512) | value[0]:
                        error = 1
                elif (value > 510) | (value != (uint32_t(nodes) << 1)):
                    error = 1
            elif index == 4:
                texts = uint7_t(value)
                if (value > 64) | ((~rounded) & (value > uint32_t(nodes))):
                    error = 1
            elif index == 5:
                codepoints = uint12_t(value)
                if value > 4095:
                    error = 1
            elif index == 6:
                expected = value
            elif index == 7:
                if (value != uint32_t(length)) | (value != (uint32_t(cp_offset)+(uint32_t(codepoints) << 2))):
                    error = 1
            elif index == 8:
                layout = value
        elif kind == 1:
            if word > 4095:
                error = 1
            palette_write = 1
        elif kind == 2:
            edge_write = 1
            if index < uint12_t(edges):
                if rounded:
                    key: uint56_t = uint56_t(word)
                    top: uint11_t = word[32:22]
                    bottom: uint11_t = word[43:33]
                    source: uint6_t = word[21:16]
                    text: uint1_t = word[15]
                    bad_order: uint1_t = (top < previous_top) | ((top == previous_top) & (key <= previous_key))
                    if ((word >> 56) != 0) | (word[55:45] > 1920) | (word[14:9] == 0) | bad_order:
                        error = 1
                    if (top >= bottom) | (bottom > 1080) | (text & (uint7_t(source) >= texts)) | ((~text) & (source >= 16)):
                        error = 1
                    previous_top = top
                    previous_key = key
                else:
                    x: uint11_t = word[10:0]
                    top: uint11_t = word[35:25]
                    bottom: uint11_t = word[46:36]
                    if ((word >> 47) != 0) | (x > 1920) | (x < previous_x) | (word[16:11] == 0):
                        error = 1
                    if (top >= bottom) | (bottom > 1080) | (word[18] & (uint7_t(word[24:19]) >= texts)):
                        error = 1
                    previous_x = x
            elif word != 0:
                error = 1
        elif kind == 3:
            text_write = 1
            if index < uint12_t(texts):
                layer: uint6_t = word[66:61]
                first: uint12_t = word[11:0]
                end: uint12_t = word[23:12]
                width: uint11_t = word[47:37]
                if ((word >> 67) != 0) | (first >= end) | (end > codepoints) | (width == 0) | (width > 1920):
                    error = 1
                if (layer == 0) | (layer < previous_layer):
                    error = 1
                previous_layer = layer
            elif word != 0:
                error = 1
        elif kind == 5:
            curve_write = 1
            if (word > uint72_t(max_delta)) | ((index < square_words) & (word != 0)):
                error = 1
        elif kind == 4:
            codepoint_write = 1
            if (word > 0x10ffff) | ((word >= 0xd800) & (word <= 0xdfff)):
                error = 1
    if byte_valid:
        if position >= length:
            error = 1
        if position >= 256:
            checksum = old_checksum + uint32_t(byte)
        zone: uint3_t = 7
        last_part: uint4_t = 3
        slot: uint12_t = 0
        if position < 36:
            zone = 0
            slot = uint12_t(position >> 2)
        elif (position >= 256) & (position < 384):
            zone = 1
            last_part = 1
            slot = uint12_t((position-256) >> 1)
        elif (position >= 512) & (position < 4608):
            zone = 2
            last_part = 7
            slot = uint12_t((position-512) >> 3)
        elif (position >= 4608) & (position < 5184):
            zone = 3
            last_part = 8
            slot = uint12_t(source_index)
        elif rounded & (position >= CURVES_OFFSET) & (position < cp_offset):
            zone = 5
            last_part = 0
            slot = uint12_t(position-CURVES_OFFSET)
        elif position >= cp_offset:
            zone = 4
            slot = uint12_t((position-cp_offset) >> 2)
        if zone == 7:
            if byte != 0:
                error = 1
        else:
            combined: uint72_t = assembled | (uint72_t(byte) << (uint7_t(part) << 3))
            assembled = combined
            if part == last_part:
                record = combined
                record_kind = zone
                record_index = slot
                record_valid = 1
                assembled = 0
                part = 0
                if zone == 3:
                    source_index = source_index + 1
            else:
                part = part + 1
        if position == (length-1):
            finishing = 1
    if old_finishing != 0:
        if old_finishing == 3:
            if (old_checksum != payload_target) | (old_received != length):
                error = 1
            ready = ~error
            finishing = 0
        else:
            finishing = old_finishing + 1
    if io_error | (length < cp_offset) | (length > max_length) | (rdc2 & (~rounded)):
        error = 1
    raw_byte = data
    # Validation accumulates into the sticky error register. Do not feed the
    # entire current byte/record validation cone back into byte intake or RAM
    # write enables. Preflight writes are blocked by the file client; copy runs
    # only with rendering disabled and never publishes a failed asset.
    raw_valid = valid & (~old_ready) & (~old_error) & (~io_error)
    raw_position = old_received
    if valid:
        received = old_received + 1
    if reset:
        received = 0
        raw_valid = 0
        record_valid = 0
        assembled = 0
        part = 0
        source_index = 0
        nodes = 0
        edges = 0
        texts = 0
        codepoints = 0
        expected = 0
        layout = 0
        checksum = 0
        expected_payload = 0
        previous_x = 0
        previous_top = 0
        previous_key = 0
        previous_layer = 0
        finishing = 0
        ready = 0
        error = 0
    writes: uint1_t = (~reset) & (~old_error) & (~io_error)
    return demand_load_t(ready=ready, error=error,
        palette_write=palette_write & writes, edge_write=edge_write & writes,
        text_write=text_write & writes, codepoint_write=codepoint_write & writes,
        index=index, data=word, edge_count=edges, text_count=texts, codepoint_count=codepoints, font_layout=layout,
        curve_write=curve_write & writes)
