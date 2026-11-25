# pyright: reportInvalidTypeForm=none
"""Register Unicode page selection and its complete map read address."""
from pypeline import *
from hardware.font_v2.types import font_v2_config_t
from hardware.font_v2.format import MAX_PAGES


@struct
class font_v2_page_t(NamedTuple):
    codepoint: uint24_t
    present: uint1_t
    map_base: uint10_t
    map_address: uint10_t
    glyph_base: uint8_t
    glyph_count: uint9_t
    overlay: uint1_t


@hw_func
def lookup_unicode_page(cp: uint24_t, config: font_v2_config_t) -> font_v2_page_t:
    lower: Reg[font_v2_page_t]
    upper: Reg[font_v2_page_t]
    saved_lower: font_v2_page_t = lower
    saved_upper: font_v2_page_t = upper
    lower = font_v2_page_t(codepoint=cp, present=0, map_base=0, map_address=0,
                              glyph_base=0, glyph_count=0, overlay=0)
    upper = font_v2_page_t(codepoint=0, present=0, map_base=0, map_address=0,
                              glyph_base=0, glyph_count=0, overlay=0)
    for page in range(MAX_PAGES):
        a: uint32_t = config.pages_a[page]
        b: uint17_t = config.pages_b[page]
        hit: uint1_t = (page < config.page_count) & (cp[23:8] == a[15:0])
        base: uint10_t = 0
        first: uint8_t = 0
        count: uint9_t = 0
        overlay: uint1_t = 0
        address: uint10_t = 0
        offset: uint8_t = uint8_t(cp[7:2])
        if a[26]:
            offset = cp[7:0]
        candidate: uint10_t = uint10_t(a[25:16]) + uint10_t(offset)
        if hit:
            base = a[25:16]
            address = candidate
            first = b[7:0]
            count = b[16:8]
            overlay = a[26]
        # V2 prefixes are unique. Register two parallel reductions so a page
        # comparison need not route through all eight entries before the cut.
        # Combining the old groups below preserves the one-clock interface.
        if page < (MAX_PAGES // 2):
            lower.present = lower.present | hit
            lower.map_base = lower.map_base | base
            lower.map_address = lower.map_address | address
            lower.glyph_base = lower.glyph_base | first
            lower.glyph_count = lower.glyph_count | count
            lower.overlay = lower.overlay | overlay
        else:
            upper.present = upper.present | hit
            upper.map_base = upper.map_base | base
            upper.map_address = upper.map_address | address
            upper.glyph_base = upper.glyph_base | first
            upper.glyph_count = upper.glyph_count | count
            upper.overlay = upper.overlay | overlay
    return font_v2_page_t(codepoint=saved_lower.codepoint,
        present=saved_lower.present | saved_upper.present,
        map_base=saved_lower.map_base | saved_upper.map_base,
        map_address=saved_lower.map_address | saved_upper.map_address,
        glyph_base=saved_lower.glyph_base | saved_upper.glyph_base,
        glyph_count=saved_lower.glyph_count | saved_upper.glyph_count,
        overlay=saved_lower.overlay | saved_upper.overlay)


@hw_func
def lookup_unicode_page_serial(cp: uint24_t, config: font_v2_config_t,
                               start: uint1_t) -> font_v2_page_t:
    """Two comparators, four pairs, initiation interval five clocks.

    Start captures the codepoint and first pair. The following four clocks
    compare registered pairs; the completed result is visible on clock five
    and remains stable until another lookup completes. Prefixes are unique.
    """
    codepoint: Reg[uint24_t] = 0
    pair: Reg[uint4_t] = 0
    a0: Reg[uint32_t] = 0
    a1: Reg[uint32_t] = 0
    b0: Reg[uint17_t] = 0
    b1: Reg[uint17_t] = 0
    enabled0: Reg[uint1_t] = 0
    enabled1: Reg[uint1_t] = 0
    selected_a: Reg[uint32_t] = 0
    selected_b: Reg[uint17_t] = 0
    present: Reg[uint1_t] = 0
    completed_cp: Reg[uint24_t] = 0
    completed_a: Reg[uint32_t] = 0
    completed_b: Reg[uint17_t] = 0
    completed_present: Reg[uint1_t] = 0
    saved_cp: uint24_t = completed_cp
    saved_a: uint32_t = completed_a
    saved_b: uint17_t = completed_b
    saved_present: uint1_t = completed_present
    old_pair: uint4_t = pair
    next_pair: uint4_t = old_pair << 1
    if start:
        next_pair = 1
    pair = next_pair
    if old_pair != 0:
        hit0: uint1_t = enabled0 & (codepoint[23:8] == a0[15:0])
        hit1: uint1_t = enabled1 & (codepoint[23:8] == a1[15:0])
        hit: uint1_t = hit0 | hit1
        # A valid font has unique prefixes. Select the matching lane in
        # parallel and keep payload writes off the prefix equality chain.
        match_a: uint32_t = 0
        match_b: uint17_t = 0
        if hit0:
            match_a = a0
            match_b = b0
        if hit1:
            match_a = match_a | a1
            match_b = match_b | b1
        chosen_a: uint32_t = selected_a | match_a
        chosen_b: uint17_t = selected_b | match_b
        found: uint1_t = present | hit
        selected_a = chosen_a
        selected_b = chosen_b
        present = found
        if old_pair[3]:
            completed_cp = codepoint
            completed_a = chosen_a
            completed_b = chosen_b
            completed_present = found
    # Capture page entries before comparison, keeping the directory mux off
    # the prefix-comparison path. Even/odd banks each have four entries.
    next_a0: uint32_t = 0
    next_a1: uint32_t = 0
    next_b0: uint17_t = 0
    next_b1: uint17_t = 0
    next_enabled0: uint1_t = 0
    next_enabled1: uint1_t = 0
    for i in range(MAX_PAGES // 2):
        if next_pair[i]:
            next_a0 = next_a0 | config.pages_a[2*i]
            next_a1 = next_a1 | config.pages_a[2*i+1]
            next_b0 = next_b0 | config.pages_b[2*i]
            next_b1 = next_b1 | config.pages_b[2*i+1]
            next_enabled0 = next_enabled0 | ((2*i) < config.page_count)
            next_enabled1 = next_enabled1 | ((2*i+1) < config.page_count)
    a0 = next_a0
    a1 = next_a1
    b0 = next_b0
    b1 = next_b1
    enabled0 = next_enabled0
    enabled1 = next_enabled1
    if start:
        codepoint = cp
        selected_a = 0
        selected_b = 0
        present = 0
    offset: uint8_t = uint8_t(saved_cp[7:2])
    if saved_a[26]:
        offset = saved_cp[7:0]
    address: uint10_t = 0
    if saved_present:
        address = uint10_t(saved_a[25:16]) + uint10_t(offset)
    return font_v2_page_t(codepoint=saved_cp, present=saved_present,
        map_base=saved_a[25:16], map_address=address,
        glyph_base=saved_b[7:0], glyph_count=saved_b[16:8], overlay=saved_a[26])
