# pyright: reportInvalidTypeForm=none
"""Issue text ahead of ordered paint using one small glyph window."""
from pypeline import *
from hardware.font_v2.packed_renderer import packed_request_t, read_queued_glyph_row
from hardware.font_v2.types import glyph_row_t, packed_font_config_t
from fpga.demand_x import END, SOLID, TEXT, x_command_t, x_pixels_t


@hw_func
def execute_packed_x(command: x_command_t, command_valid: uint1_t,
                     config: packed_font_config_t, ready: uint1_t,
                     text_data: uint24_t, font_a: uint36_t, font_b: uint36_t,
                     row_width: uint11_t, start: uint1_t, cancel: uint1_t,
                     take: uint1_t) -> x_pixels_t:
    # Register the row-owner controls at the X actor boundary. Y and the
    # producer still gate external packets/font requests immediately; the X
    # actor receives the same control sequence one cycle later. This prevents
    # the row writer's distant request-start FF from directly feeding X's
    # compare/align/window path. The mailbox and all cursors reset together.
    local_start: Reg[uint1_t] = 0
    local_cancel: Reg[uint1_t] = 1
    local_ready: Reg[uint1_t] = 0
    x_start: uint1_t = local_start
    x_cancel: uint1_t = local_cancel
    x_ready: uint1_t = local_ready
    local_start = start
    local_cancel = cancel
    local_ready = ready

    # Issue may step past solid paint and enqueue the next text request.
    # Compose and paint keep independent cursors so clipped text can drain
    # while later solid commands paint. A slot is released after both pass it.
    commands: Reg[x_command_t[4]]
    ends: Reg[uint12_t[4]]
    origins: Reg[int13_t[4]]
    write_ptr: Reg[uint3_t] = 0
    issue_ptr: Reg[uint3_t] = 0
    paint_ptr: Reg[uint3_t] = 0
    compose_ptr: Reg[uint3_t] = 0
    running: Reg[uint1_t] = 0
    fault: Reg[uint1_t] = 0
    produced: Reg[uint12_t] = 0
    started: Reg[uint1_t] = 0
    cursor: Reg[uint12_t] = 0
    window: Reg[uint21_t] = 0
    drained: Reg[uint1_t] = 0
    mailbox: Reg[glyph_row_t]
    # These values are computed when a glyph first enters its mailbox, rather
    # than in the same cycle that it is merged into the shifting window.
    mail_right21: Reg[int14_t] = 0
    # Pre-align each glyph as it enters the mailbox. The compositor sees
    # only registered bits, never the glyph-origin subtraction/barrel cone.
    # Keep the original masked bits so an alignment prepared for an older
    # compose frontier can be refreshed without re-reading the font.
    mail_masked_bits: Reg[uint21_t] = 0
    mail_aligned_bits: Reg[uint21_t] = 0
    mail_alignment_front: Reg[int13_t] = 0
    mail_valid: Reg[uint1_t] = 0
    mail_last: Reg[uint1_t] = 0
    mail_span: Reg[uint2_t] = 0
    write: uint3_t = write_ptr
    issue: uint3_t = issue_ptr
    paint: uint3_t = paint_ptr
    compose: uint3_t = compose_ptr
    output_x: uint12_t = produced
    front: uint12_t = cursor
    pixels: uint21_t = window
    text_started: uint1_t = started
    text_drained: uint1_t = drained
    old_valid: uint1_t = mail_valid
    old_last: uint1_t = mail_last
    old_span: uint2_t = mail_span
    saved_fault: uint1_t = fault
    # Snapshot ALL consumed mailbox state before the glyph reader can write.
    # New glyphs arrive only when old_valid is false, so their metadata,
    # prepared pixels, and right edge cannot affect this cycle's composition.
    saved_glyph: glyph_row_t = mailbox
    saved_mail_right21: int14_t = mail_right21
    aligned_glyph: uint21_t = mail_aligned_bits
    saved_masked_bits: uint21_t = mail_masked_bits
    saved_alignment_front: int13_t = mail_alignment_front
    active: uint1_t = running & x_ready & (~x_cancel) & (~x_start)
    can_write: uint1_t = active & (uint3_t(write-paint) != 4) & (uint3_t(write-compose) != 4)

    next_issue: x_command_t = commands[issue[1:0]]
    issue_valid: uint1_t = active & (issue != write) & (next_issue.op == TEXT) & (
        output_x >= uint12_t(next_issue.issue_x))
    request: packed_request_t = packed_request_t(first=next_issue.text_start,
        end=next_issue.text_end, y=uint6_t(next_issue.row_y),
        origin=origins[issue[1:0]], span=issue[1:0])
    glyph = read_queued_glyph_row(config, text_data, font_a, font_b, request,
        issue_valid, (~active), ~old_valid)
    if glyph.valid & (~old_valid):
        mailbox = glyph.row
        mail_right21 = int14_t(glyph.row.origin) + int14_t(21)
        glyph_mask: uint21_t = uint21_t((uint22_t(1) << glyph.row.width) - 1)
        # If the glyph is ahead of the current compose frontier, the
        # compositor advances exactly to its origin before merging it.
        # Otherwise it merges at the current frontier. The alignment is
        # therefore calculated against max(front, glyph.origin).
        intake_front: int13_t = int13_t(front)
        if glyph.row.origin > intake_front:
            intake_front = glyph.row.origin
        intake_shift: uint5_t = uint5_t(intake_front) - uint5_t(glyph.row.origin)
        mail_masked_bits = glyph.row.bits & glyph_mask
        mail_aligned_bits = (glyph.row.bits & glyph_mask) >> intake_shift
        mail_alignment_front = intake_front
        mail_valid = 1
        mail_last = glyph.last
        mail_span = glyph.span
    if active & (issue != write):
        if (next_issue.op != TEXT) | (issue_valid & glyph.request_ready):
            issue_ptr = issue+1

    next_paint: x_command_t = commands[paint[1:0]]
    paint_end: uint12_t = ends[paint[1:0]]
    next_compose: x_command_t = commands[compose[1:0]]
    compose_end: uint12_t = ends[compose[1:0]]
    paint_here: uint1_t = active & (paint != write)
    compose_here: uint1_t = active & (compose != issue)
    paint_text: uint1_t = paint_here & (next_paint.op == TEXT) & (paint == compose) & text_started
    matching_glyph: uint1_t = old_valid & (old_span == compose[1:0])
    # Register updates below are one-hot masks, not a nested mux that lets
    # row-ready/compose control enter the variable-shift datapath.
    clear_window: uint1_t = compose_here & (next_compose.op == TEXT) & (~text_started)
    # Calculate the shifter's select and input unconditionally from prior-
    # cycle mailbox/cursor registers. In particular, row ready/cancel/start
    # must not gate the arithmetic operand cone into the barrel shifter.
    # Alignment was committed with the mailbox payload. The merge no
    # longer depends on an origin subtract and 21-bit variable shift.
    glyph_within_window: uint1_t = int14_t(front) < saved_mail_right21
    # The original compose branch admits a glyph iff this exact set of
    # conditions is satisfied; front == compose_end cannot merge a glyph.
    # The current compose cursor can advance after mailbox admission,
    # particularly across a queued-span handoff or under backpressure.
    # Only the alignment for max(front, origin) may be merged. Refresh stale
    # alignment into registers and retry the same glyph on the next cycle.
    wanted_alignment_front: int13_t = int13_t(front)
    if saved_glyph.origin > wanted_alignment_front:
        wanted_alignment_front = saved_glyph.origin
    alignment_fresh: uint1_t = saved_alignment_front == wanted_alignment_front
    if matching_glyph & (~alignment_fresh):
        refresh_shift: uint5_t = uint5_t(wanted_alignment_front) - uint5_t(saved_glyph.origin)
        mail_aligned_bits = saved_masked_bits >> refresh_shift
        mail_alignment_front = wanted_alignment_front
    merge_candidate: uint1_t = (compose_here & (next_compose.op != SOLID) &
        (~clear_window) & matching_glyph & (front < compose_end) &
        (saved_glyph.kind == 0) & (saved_glyph.origin <= int13_t(front)) &
        glyph_within_window)
    merge_window: uint1_t = merge_candidate & alignment_fresh
    # Compute the same frontier priority as before, but preserve its
    # individual predicates. Packet-valid can then be decided from three
    # parallel equality checks instead of safe_end -> 12-bit subtract ->
    # zero test -> the output/cursor register enables.
    pending_ink: uint1_t = (~text_drained) & ((~matching_glyph) | (saved_glyph.kind == 0))
    front_limited: uint1_t = pending_ink & ((~matching_glyph) | (saved_glyph.origin <= int13_t(front)))
    origin_limited: uint1_t = pending_ink & (~front_limited) & (saved_glyph.origin < int13_t(compose_end))
    safe_end: uint12_t = compose_end
    if front_limited:
        safe_end = front
    elif origin_limited:
        safe_end = uint12_t(saved_glyph.origin)
    # A gap before the next glyph is safe to paint. A glyph at or left of
    # the frontier can merge (or be clipped away) without waiting for VGA.
    if compose_here:
        if next_compose.op == SOLID:
            compose_ptr = compose+1
        elif (next_compose.op == TEXT) & (~text_started):
            started = 1
            drained = 0
            cursor = uint12_t(next_compose.paint_x)
        elif matching_glyph:
            if (((front == compose_end) | (saved_glyph.origin <= int13_t(front)) |
                 (saved_glyph.kind != 0)) & ((~merge_candidate) | alignment_fresh)):
                # Glyph ink is applied independently through merge_window;
                # this control block only retires the mailbox token.
                mail_valid = 0
                drained = old_last
        if text_started & text_drained & (front == compose_end):
            compose_ptr = compose+1
            started = 0

    limit: uint12_t = paint_end
    if next_paint.op == TEXT:
        limit = safe_end
    # A packet contains at most eight pixels. Avoid a 12-bit subtract
    # feeding the count register and window shifter. Split the 12-bit
    # positions into a 9-bit block and a 3-bit pixel offset.
    output_low: uint3_t = uint3_t(output_x)
    limit_low: uint3_t = uint3_t(limit)
    output_block: uint9_t = uint9_t(output_x >> 3)
    limit_block: uint9_t = uint9_t(limit >> 3)
    next_block: uint9_t = output_block + uint9_t(1)
    low_borrow: uint1_t = limit_low < output_low
    same_block: uint1_t = limit_block == output_block
    following_block: uint1_t = limit_block == next_block
    # Exact modulo-4096 tests for available in [0,7] and [0,8].
    # The 4095 -> 0 transition is covered by next_block's 9-bit wrap.
    short_distance: uint1_t = (((~low_borrow) & same_block) |
        (low_borrow & following_block))
    within_eight: uint1_t = short_distance | (
        following_block & (limit_low == output_low))
    short_count: uint3_t = limit_low - output_low
    count: uint4_t = 8
    if short_distance:
        count = uint4_t(short_count)
    bits: uint8_t = 0
    background: uint6_t = next_paint.layer
    if next_paint.op == TEXT:
        bits = uint8_t(pixels)
        background = next_paint.background
    # For SOLID, limit is paint_end. For TEXT, limit is precisely one of
    # front, origin, and compose_end, in that priority order. Avoid routing
    # the selected 12-bit limit through available just to test nonzero.
    text_space: uint1_t = ((front_limited & (front != output_x)) |
        (origin_limited & (uint12_t(saved_glyph.origin) != output_x)) |
        ((~front_limited) & (~origin_limited) & (compose_end != output_x)))
    solid_space: uint1_t = paint_end != output_x
    offer: uint1_t = paint_here & (((next_paint.op == SOLID) & solid_space) |
        (paint_text & text_space))
    done: uint1_t = 0
    if paint_here & (next_paint.op == END):
        if (output_x == uint12_t(row_width)) & (compose == paint):
            done = 1
            running = 0
        elif output_x != uint12_t(row_width):
            fault = 1
    elif offer & take:
        next_x: uint12_t = output_x + 8
        if within_eight:
            next_x = limit
        produced = next_x
        if paint_text:
            cursor = next_x
        if within_eight & (limit == paint_end):
            paint_ptr = paint+1
    if paint_here & (next_paint.op != END):
        if (paint_end > uint12_t(row_width)) | (next_paint.length == 0) | (
            output_x < uint12_t(next_paint.paint_x)) | (next_paint.op > TEXT):
            fault = 1
    # Read occupied slots before writing the free one. A same-cycle bypass
    # from the enqueue port would add a mux to all three cursor paths.
    # Packet consumption wins over a same-cycle composition; clearing a new
    # text span wins over merging. Each data path is independent, then masked
    # AFTER its barrel shift/comparison. Do not put active into shift select.
    shift_window: uint1_t = offer & take & paint_text
    keep_window: uint1_t = (~shift_window) & (~clear_window)
    merge_ink: uint1_t = merge_window & keep_window
    # A subtraction by a one-bit predicate synthesizes a 21-bit carry
    # chain on the glyph-origin->window critical path. Use constant-valued
    # selection instead: the selected bits must simply all equal the flag.
    keep_mask: uint21_t = uint21_t(0x1fffff) if keep_window else uint21_t(0)
    shift_mask: uint21_t = uint21_t(0x1fffff) if shift_window else uint21_t(0)
    ink_mask: uint21_t = uint21_t(0x1fffff) if merge_ink else uint21_t(0)
    # Perform only the three-bit partial shift on the variable-shift
    # datapath. The eight-pixel case is a constant wiring operation.
    partial_shifted: uint21_t = pixels >> uint5_t(short_count)
    shifted_pixels: uint21_t = pixels >> 8
    if short_distance:
        shifted_pixels = partial_shifted
    window = ((pixels & keep_mask) | (shifted_pixels & shift_mask) |
              (aligned_glyph & ink_mask))
    if command_valid & can_write:
        commands[write[1:0]] = command
        ends[write[1:0]] = uint12_t(command.paint_x) + uint12_t(command.length)
        origins[write[1:0]] = int13_t(command.paint_x) - int13_t(command.skip)
        write_ptr = write+1

    if x_start | x_cancel | (~x_ready):
        write_ptr = 0
        issue_ptr = 0
        paint_ptr = 0
        compose_ptr = 0
        # The scheduler can cancel the previous job and start row zero together.
        running = x_start & x_ready
        produced = 0
        started = 0
        mail_valid = 0
        fault = 0
    return x_pixels_t(command_ready=can_write, text_address=glyph.text_address,
        font_address_a=glyph.font_address_a, font_address_b=glyph.font_address_b,
        valid=offer, bits=bits, count=count, layer=next_paint.layer,
        background=background, x=output_x, done=done, error=saved_fault,
        font_enable=glyph.enable, fault_kind=uint4_t(0))
