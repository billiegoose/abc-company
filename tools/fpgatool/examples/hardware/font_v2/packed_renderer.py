# pyright: reportInvalidTypeForm=none
"""Three-clock glyph rows using the two read ports of packed font memory."""
from pypeline import *
from hardware.font_v2.types import glyph_row_t, packed_font_config_t
from hardware.font_v2.row_address import prepare_row_address, finish_row_address, row_address_input_t, row_address_stage_t


@struct
class token_t(NamedTuple):
    index: uint12_t
    kind: uint2_t  # 0 glyph, 1 newline, 2 end, 3 bubble
    span: uint2_t = 0
    last: uint1_t = 0
    y: uint6_t = 0
    origin: int13_t = 0


@struct
class packed_request_t(NamedTuple):
    first: uint12_t
    end: uint12_t
    y: uint6_t
    origin: int13_t
    span: uint2_t


@struct
class row_tag_t(NamedTuple):
    token: token_t
    width: uint5_t
    ink: uint1_t


@struct
class packed_reader_t(NamedTuple):
    row: glyph_row_t
    valid: uint1_t
    enable: uint1_t
    text_address: uint12_t
    font_address_a: uint10_t
    font_address_b: uint10_t
    request_ready: uint1_t
    span: uint2_t
    last: uint1_t


@hw_func
def read_packed_rows(config: packed_font_config_t, text_data: uint24_t,
                          font_a: uint36_t, font_b: uint36_t,
                          y: uint6_t, first: uint12_t, limit: uint12_t, origin: int13_t,
                          start: uint1_t, stop: uint1_t, take: uint1_t,
                          single_line: uint1_t, queued_mode: uint1_t,
                          request: packed_request_t, request_valid: uint1_t) -> packed_reader_t:
    phase: Reg[uint2_t] = 0
    running: Reg[uint1_t] = 0
    cursor: Reg[uint12_t] = 0
    source_done: Reg[uint1_t] = 0
    source: Reg[packed_request_t]
    source_last: Reg[uint12_t] = 0
    pending: Reg[packed_request_t]
    pending_valid: Reg[uint1_t] = 0
    prime_text: Reg[uint1_t] = 0
    mail_span: Reg[uint2_t] = 0
    mail_last: Reg[uint1_t] = 0
    address_a: Reg[uint10_t] = 0
    address_b: Reg[uint10_t] = 0
    map_tag: Reg[token_t] = token_t(index=0, kind=3)
    map_page: Reg[uint2_t] = 0  # 0 missing, 1 overlaid, 2 direct
    map_byte: Reg[uint2_t] = 0
    mapped_tag: Reg[token_t] = token_t(index=0, kind=3)
    mapped_glyph: Reg[uint8_t] = 0
    mapped_crop: Reg[uint3_t] = 0
    map_local: Reg[uint1_t] = 0
    meta_tag: Reg[token_t] = token_t(index=0, kind=3)
    meta_crop: Reg[uint3_t] = 0
    desc_tag: Reg[token_t] = token_t(index=0, kind=3)
    desc: Reg[uint36_t] = 0
    crop: Reg[uint12_t] = 0
    row_prepared: Reg[row_address_stage_t]
    row_token: Reg[token_t] = token_t(index=0, kind=3)
    row_width: Reg[uint5_t] = 0
    row_bank: Reg[uint1_t] = 0
    row_select: Reg[uint2_t] = 0
    row_ink: Reg[uint1_t] = 0
    row_id: Reg[uint9_t] = 0
    read_tag: Reg[row_tag_t] = row_tag_t(token=token_t(index=0, kind=3), width=0, ink=0)
    pattern_tag: Reg[row_tag_t] = row_tag_t(token=token_t(index=0, kind=3), width=0, ink=0)
    output_tag: Reg[row_tag_t] = row_tag_t(token=token_t(index=0, kind=3), width=0, ink=0)
    output_bits: Reg[uint21_t] = 0
    recent_class: Reg[uint5_t] = 0
    older_class: Reg[uint5_t] = 0
    recent_width: Reg[uint5_t] = 0
    older_width: Reg[uint5_t] = 0
    kern_recent: Reg[uint10_t] = 0
    kern_older: Reg[uint10_t] = 0
    kern_select: Reg[uint3_t] = 0
    recent_base: Reg[int7_t] = 0
    older_base: Reg[int7_t] = 0
    kern_read_select: Reg[uint3_t] = 0
    kern_read_recent: Reg[int7_t] = 0
    kern_read_older: Reg[int7_t] = 0
    recent_amount: Reg[uint4_t] = 0
    older_amount: Reg[uint4_t] = 0
    recent_step: Reg[int7_t] = 0
    older_step: Reg[int7_t] = 0
    recent_origin: Reg[int13_t] = 0
    older_origin: Reg[int13_t] = 0
    history: Reg[uint2_t] = 0
    candidate_recent: Reg[int13_t] = 0
    candidate_older: Reg[int13_t] = 0
    mail: Reg[glyph_row_t]
    mail_valid: Reg[uint1_t] = 0

    priming: uint1_t = prime_text
    prime_text = 0
    cycle: uint2_t = phase
    current: packed_request_t = source
    old_source_done: uint1_t = source_done
    old_running: uint1_t = running
    occupied: uint1_t = pending_valid
    accept: uint1_t = queued_mode & request_valid & (~occupied) & (~stop)
    next_request: packed_request_t = pending
    next_valid: uint1_t = occupied | accept
    if accept:
        next_request = request
        pending = request
        pending_valid = 1
    switch: uint1_t = next_valid & (~old_running)
    saved_cursor: uint12_t = cursor
    issued_a: uint10_t = address_a
    issued_b: uint10_t = address_b
    saved_mail: glyph_row_t = mail
    saved_span: uint2_t = mail_span
    saved_last: uint1_t = mail_last
    offered: uint1_t = mail_valid & (~start) & (~stop)
    # A flush clears valid tags and parks the BRAM ports below. Let the
    # invalid payload registers advance on that edge so start/stop does not
    # fan out through every phase enable and the mailbox payload.
    advance: uint1_t = running & ((~mail_valid) | take) & (~priming)
    read_enable: uint1_t = advance & (~start) & (~stop)
    if offered & take:
        mail_valid = 0

    if advance & (cycle == 0):
        # Issued now: Unicode map and the preceding glyph's metadata.
        lookup = finish_row_address(row_prepared)
        address_a = lookup.address
        row_select = lookup.byte_select
        row_ink = lookup.ink
        address_b = config.patterns_base + uint10_t(row_id)
        pattern_tag = read_tag
        recent_amount = uint4_t(font_a[31:0] >> (uint5_t(kern_read_select) << 2))
        older_amount = uint4_t(font_b[31:0] >> (uint5_t(kern_read_select) << 2))
        phase = 1

    elif advance & (cycle == 1):
        # Issued now: row ID and an earlier glyph's pattern.
        address_a = kern_recent
        address_b = kern_older
        recent_step = kern_read_recent - int7_t(recent_amount)
        older_step = kern_read_older - int7_t(older_amount)
        kern_read_select = kern_select
        kern_read_recent = recent_base
        kern_read_older = older_base
        # Publish after a dedicated select/compare cycle. At the next
        # phase 2 the newly committed origin is ready for the next glyph.
        tag: row_tag_t = output_tag
        if tag.token.kind != 3:
            placed: int13_t = origin
            if queued_mode:
                placed = tag.token.origin
            if history != 0:
                placed = candidate_recent
            if (history == 2) & (candidate_older > candidate_recent):
                placed = candidate_older
            bits: uint21_t = 0
            if tag.ink:
                bits = output_bits
            following: uint12_t = tag.token.index
            if tag.token.kind != 2:
                following = following + 1
            if tag.token.kind == 0:
                older_origin = recent_origin
                recent_origin = placed
                if history != 2:
                    history = history + 1
            if queued_mode:
                # The source may already be issuing the next span while this
                # terminal glyph retires. Only the final drained span parks RAM.
                if tag.token.last:
                    history = 0
                if tag.token.last & old_source_done & (tag.token.span == current.span) & (~next_valid):
                    running = 0
            elif tag.token.kind != 0:
                running = 0
            mail_span = tag.token.span
            mail_last = tag.token.last
            mail = glyph_row_t(bits=bits, width=tag.width, backtrack=0, origin=placed,
                               index=tag.token.index, after=following, kind=tag.token.kind)
            mail_valid = 1
        desc = font_b
        desc_tag = meta_tag
        crop = (uint12_t(meta_crop) << 9) | uint12_t(font_b[35:27])
        mapped_tag = map_tag
        mapped_glyph = 0
        mapped_crop = config.fallback_crop_high
        map_local = 0
        if map_page == 1:
            mapped_glyph = font_a[28:21]
            mapped_crop = font_a[31:29]
        elif map_page == 2:
            entry: uint8_t = uint8_t(font_a[31:0] >> (uint5_t(map_byte) << 3))
            mapped_glyph = uint8_t(entry[3:0])
            mapped_crop = entry[6:4]
            map_local = entry[3:0] != 15
            if entry[3:0] == 15:
                mapped_glyph = 0
        phase = 2

    elif advance & (cycle == 2):
        # Issued now: the two history kerning words for the same glyph.
        candidate_recent = recent_origin + int13_t(recent_step)
        candidate_older = older_origin + int13_t(older_step)
        row_byte: uint8_t = uint8_t(font_a[31:0] >> (uint5_t(row_select) << 3))
        row_id = (uint9_t(row_bank) << 8) | uint9_t(row_byte)
        read_tag = row_tag_t(token=row_token, width=row_width, ink=row_ink)
        glyph_y: uint6_t = y
        if queued_mode:
            glyph_y = desc_tag.y
        row_prepared = prepare_row_address(row_address_input_t(
            crop_word=uint32_t(crop), crop_select=0, y=glyph_y,
            glyph_base=desc[10:0], rows_base=config.rows_base))
        row_token = desc_tag
        row_width = desc[25:21]
        row_bank = desc[26]
        right: uint5_t = desc[20:16]
        kern_recent = config.kerning_base + ((uint10_t(recent_class) << 2) | uint10_t(right[4:3]))
        kern_older = config.kerning_base + ((uint10_t(older_class) << 2) | uint10_t(right[4:3]))
        kern_select = right[2:0]
        recent_base = int7_t(recent_width) + int7_t(config.spacing)
        older_base = int7_t(older_width) + int7_t(config.spacing)
        if desc_tag.kind == 0:
            older_class = recent_class
            older_width = recent_width
            recent_class = desc[15:11]
            recent_width = desc[25:21]
        address_b = config.metadata_base + uint10_t(mapped_glyph)
        if map_local:
            address_b = config.metadata_base + uint10_t(config.direct_first) + uint10_t(mapped_glyph)
        meta_tag = mapped_tag
        meta_crop = mapped_crop

        prefix: uint16_t = text_data[23:8]
        low: uint8_t = text_data[7:0]
        map_byte = low[1:0]
        map_page = 0
        address_a = config.patterns_base + uint10_t(low)
        if prefix == 0:
            map_page = 1
        elif prefix == 0x25:
            map_page = 2
            address_a = config.direct_map_base + uint10_t(low[7:2])
        token_kind: uint2_t = 3
        last: uint1_t = 0
        if queued_mode:
            if not old_source_done:
                if saved_cursor == current.end:
                    token_kind = 2
                    last = 1
                else:
                    cursor = saved_cursor + 1
                    last = saved_cursor == source_last
                    if text_data >= 32:
                        token_kind = 0
                    elif last:
                        token_kind = 2
                if last:
                    source_done = 1
            switch = next_valid & (old_source_done | last)
        elif not old_source_done:
            if saved_cursor == limit:
                source_done = 1
                token_kind = 2
            else:
                cursor = saved_cursor + 1
                if (text_data == 10) & (~single_line):
                    token_kind = 1
                    source_done = 1
                elif text_data >= 32:
                    token_kind = 0
        map_tag = token_t(index=saved_cursor, kind=token_kind, span=current.span,
                          last=last, y=current.y, origin=current.origin)
        phase = 0

    # Delay pixel/tag capture to phase 0 via a register. The placement
    # calculation for that glyph publishes in phase 1 of the next group.
    held_pattern_tag: Reg[row_tag_t] = row_tag_t(token=token_t(index=0, kind=3), width=0, ink=0)
    held_pattern: Reg[uint21_t] = 0
    if advance & (cycle == 0):
        output_tag = held_pattern_tag
        output_bits = held_pattern
    elif advance & (cycle == 2):
        held_pattern_tag = pattern_tag
        held_pattern = font_b[20:0]

    if switch:
        source = next_request
        source_last = next_request.end - uint12_t(1)
        cursor = next_request.first
        source_done = 0
        pending_valid = 0
        running = 1
        # Keep the phase reached at retirement. Rewinding would replay a
        # terminal token still held in the pattern stage. Only the text RAM
        # needs a clock to pick up the new first address.
        prime_text = ~old_running

    if start | stop:
        bubble: token_t = token_t(index=0, kind=3)
        empty: row_tag_t = row_tag_t(token=bubble, width=0, ink=0)
        map_tag = bubble
        mapped_tag = bubble
        meta_tag = bubble
        desc_tag = bubble
        row_token = bubble
        read_tag = empty
        pattern_tag = empty
        held_pattern_tag = empty
        output_tag = empty
        mail_valid = 0
        phase = 0
        cursor = first
        source_done = 0
        running = start & (~stop)
        history = 0
        pending_valid = 0
        prime_text = 0

    return packed_reader_t(row=saved_mail, valid=offered, enable=read_enable,
        text_address=saved_cursor, font_address_a=issued_a, font_address_b=issued_b,
        request_ready=(~occupied) & (~stop), span=saved_span, last=saved_last)


@hw_func
def read_packed_glyph_row(config: packed_font_config_t, text_data: uint24_t,
                          font_a: uint36_t, font_b: uint36_t,
                          y: uint6_t, first: uint12_t, limit: uint12_t, origin: int13_t,
                          start: uint1_t, stop: uint1_t, take: uint1_t,
                          single_line: uint1_t) -> packed_reader_t:
    empty: packed_request_t = packed_request_t(first=0, end=0, y=0, origin=0, span=0)
    return read_packed_rows(config, text_data, font_a, font_b, y, first, limit, origin,
                            start, stop, take, single_line, uint1_t(0), empty, uint1_t(0))


@hw_func
def read_queued_glyph_row(config: packed_font_config_t, text_data: uint24_t,
                          font_a: uint36_t, font_b: uint36_t, request: packed_request_t,
                          valid: uint1_t, stop: uint1_t, take: uint1_t) -> packed_reader_t:
    return read_packed_rows(config, text_data, font_a, font_b, uint6_t(0), uint12_t(0),
        uint12_t(0), int13_t(0), uint1_t(0), stop, take, uint1_t(1), uint1_t(1), request, valid)
