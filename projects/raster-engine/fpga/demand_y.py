# pyright: reportInvalidTypeForm=none
"""Span-level Y interpreter for RD03 rectangles and visual lines.

Walk X-sorted endpoints and maintain solid counts plus text ownership bits.
The selected text remains an executable Unicode-range command. No font access,
glyph allocation, pixel sweep or per-pixel layer reduction occurs here.
Y lifetimes insert/remove nodes; row N is the current row minus node origin.
"""
from pypeline import *
from ram import make_ram
from fpga.demand_x import x_command_t, SOLID, TEXT, END, TEXT_LEAD
from fpga.demand_words import make_words64, make_words72, words72_t
from fpga.demand_span import make_span_resolver, span_snapshot_t, span_resolver_t

uint7_t = make_uint_t(7)
uint25_t = make_uint_t(25)
uint56_t = make_uint_t(56)
uint72_t = make_uint_t(72)
int14_t = make_int_t(14)


@struct
class y_upload_t(NamedTuple):
    enable: uint1_t
    kind: uint1_t  # 0 endpoint, 1 TEXT descriptor
    index: uint9_t
    data: uint72_t


@struct
class y_command_t(NamedTuple):
    valid: uint1_t
    command: x_command_t
    done: uint1_t
    error: uint1_t
    fault_kind: uint4_t


@struct
class bank_edge_response_t(NamedTuple):
    valid: uint1_t
    key: uint56_t
    row: uint11_t
    frame: uint32_t
    generation: uint32_t


@struct
class bank_y_status_t(NamedTuple):
    output: y_command_t
    read: uint1_t
    address: uint9_t


@struct
class edge_source_result_t(NamedTuple):
    data: uint64_t
    valid: uint1_t


@hw_func
def decode_bank_endpoint(key: uint56_t) -> uint25_t:
    # Undo the ordering-key field permutation. Lifetime and stable identity
    # are not part of the compositor's 25-bit RD03 endpoint payload.
    return (uint25_t(uint11_t(key >> 45))
        | (uint25_t(uint6_t(key >> 9)) << 11)
        | (uint25_t(uint1_t(key >> 44)) << 17)
        | (uint25_t(uint7_t(key >> 15)) << 18))


@struct
class overlap_status_t(NamedTuple):
    solids: uint64_t
    texts: uint64_t
    error: uint1_t


@hw_func
def streaming_overlap(start: uint1_t, apply: uint1_t,
                      endpoint: uint25_t) -> overlap_status_t:
    # Every solid layer owns its arithmetic feedback path. The endpoint
    # selects a lane, not a shared counter read/modify/write datapath.
    # An unoccupied lane has logical count zero; stale payload is private.
    values: Reg[uint9_t[64]]
    solids: Reg[uint64_t] = 1
    texts: Reg[uint64_t] = 0
    old_solids: uint64_t = solids
    old_texts: uint64_t = texts
    layer: uint6_t = endpoint[16:11]
    source: uint6_t = endpoint[24:19]
    is_text: uint1_t = endpoint[18]
    entering: uint1_t = endpoint[17]
    solid_apply: uint1_t = apply & (~start) & (~is_text)
    text_apply: uint1_t = apply & (~start) & is_text
    delta: uint9_t = 511
    if entering:
        delta = 1
    next_solids: uint64_t = 1
    lane_errors: uint64_t = uint64_t(solid_apply & (layer == 0))
    for i in range(1,64):
        present: uint1_t = uint1_t(old_solids >> i)
        count: uint9_t = values[i]
        selected: uint1_t = solid_apply & (layer == i)
        overflow: uint1_t = entering & present & (count == 256)
        underflow: uint1_t = (~entering) & (~present)
        bad: uint1_t = overflow | underflow
        updated: uint1_t = present
        if selected & (~bad):
            next_count: uint9_t = count + delta
            if not present:
                next_count = 1
            values[i] = next_count
            updated = entering | (count != 1)
        if start:
            updated = 0
        next_solids = next_solids | (uint64_t(updated) << i)
        lane_errors = lane_errors | (uint64_t(selected & bad) << i)
    solids = next_solids
    text_bit: uint64_t = uint64_t(1) << source
    text_present: uint1_t = (old_texts & text_bit) != 0
    text_error: uint1_t = text_apply & (entering == text_present)
    if start:
        texts = 0
    elif text_apply & (~text_error):
        if entering:
            texts = old_texts | text_bit
        else:
            texts = old_texts & (~text_bit)
    return overlap_status_t(solids=old_solids,texts=old_texts,
        error=(lane_errors != 0) | text_error)


@hw_func
def highest8(bits: uint8_t) -> uint3_t:
    result: uint3_t = 0
    for i in range(8):
        if bits[i]:
            result = uint3_t(i)
    return result


@hw_func
def groups(mask: uint64_t) -> uint8_t:
    result: uint8_t = 0
    for i in range(8):
        result = result | (uint8_t(uint8_t(mask >> (i*8)) != 0) << i)
    return result


def make_demand_y(image=None, shared_memory=False, *, banked=False, descriptor_source=None):
    source_is_banked = int(banked)
    # The banked source reserves at request formation, before the registered
    # address, synchronous response, raw/check stages and FIFO retirement.
    # Eight slots cover this latency without periodic reservation bubbles.
    # Preserve the production legacy source's original four-slot queue.
    queue_capacity = 8 if banked else 4
    queue_index_t = uint3_t if banked else uint2_t
    reservation_t = uint4_t if banked else uint3_t
    if descriptor_source is not None:
        if shared_memory or not banked:
            raise ValueError("descriptor checkpoint requires private banked composition")
        sources = descriptor_source
    elif shared_memory:
        from fpga.demand_memory import read_texts
        sources = read_texts
    else:
        sources = make_words72(64, None if image is None else image.texts)
    if banked:
        resolve_span = make_span_resolver(sources)

        @hw_func
        def legacy_text(write_address: uint6_t, write_data: uint72_t, write_enable: uint1_t,
                        read_address: uint6_t, read_enable: uint1_t) -> words72_t:
            return words72_t(valid=0,data=0)

        @hw_func
        def read_source(upload: y_upload_t, address: uint9_t, enable: uint1_t,
                        response: bank_edge_response_t, row: uint11_t,
                        frame: uint32_t, generation: uint32_t) -> edge_source_result_t:
            # Only the one-clock response to an issued request is consumed.
            # The owner must retain its lease until all responses retire.
            good: uint1_t = response.valid & (response.row == row) & (response.frame == frame) & (response.generation == generation)
            return edge_source_result_t(data=uint64_t(decode_bank_endpoint(response.key)), valid=good)
    else:
        legacy_text = sources

        @hw_func
        def resolve_span(span: span_snapshot_t, valid: uint1_t, finished: uint1_t,
                         row: uint11_t, active: uint1_t, reset: uint1_t, take: uint1_t,
                         upload_address: uint6_t, upload_data: uint72_t,
                         upload_enable: uint1_t) -> span_resolver_t:
            return span_resolver_t(ready=0,valid=0,done=0,error=0,fault_kind=0,
                command=x_command_t(op=END,length=0,layer=0,background=0,
                    text_start=0,text_end=0,text_width=0,skip=0,row_y=0))

        if shared_memory:
            from fpga.demand_memory import read_edges
            endpoints = read_edges
        else:
            endpoints = make_words64(512, None if image is None else image.edges)

        @hw_func
        def read_source(upload: y_upload_t, address: uint9_t, enable: uint1_t,
                        response: bank_edge_response_t, row: uint11_t,
                        frame: uint32_t, generation: uint32_t) -> edge_source_result_t:
            e = endpoints(upload.index, uint64_t(upload.data), upload.enable & (~upload.kind), address, enable)
            return edge_source_result_t(data=e.data, valid=e.valid)
    if banked:
        @hw_func
        def legacy_count(address: uint6_t, data: uint9_t, write: uint1_t,
                         read_address: uint6_t, read: uint1_t) -> uint9_t:
            return uint9_t(0)
    else:
        counts, _ = make_ram(uint9_t, 64, ports=('w', 'r'), read_latency=1)

        @hw_func
        def legacy_count(address: uint6_t, data: uint9_t, write: uint1_t,
                         read_address: uint6_t, read: uint1_t) -> uint9_t:
            c = counts(counts.p0_in_t(addr=address,wr_data=data,wr_en=write,valid=write),
                       counts.p1_in_t(addr=read_address,valid=read))
            return c.p1.rd_data

    @hw_func
    def produce(row: uint11_t, edge_count: uint10_t, upload: y_upload_t,
                start: uint1_t, cancel: uint1_t, take: uint1_t,
                frame: uint32_t, generation: uint32_t,
                response: bank_edge_response_t) -> bank_y_status_t:
        target_frame: Reg[uint32_t] = 0
        target_generation: Reg[uint32_t] = 0
        edge_request_address: Reg[uint9_t] = 0
        edge_request_valid: Reg[uint1_t] = 0
        edge_response_due: Reg[uint1_t] = 0
        edge_cursor: Reg[uint9_t] = 0
        edge_remaining: Reg[uint10_t] = 0
        edge_raw: Reg[uint64_t] = 0
        edge_raw_valid: Reg[uint1_t] = 0
        edge_raw_good: Reg[uint1_t] = 0
        edge_checked: Reg[uint25_t] = 0
        edge_checked_valid: Reg[uint1_t] = 0
        edge_checked_match: Reg[uint1_t] = 0
        edge_reservations: Reg[reservation_t] = 0
        edge_queue: Reg[uint25_t[queue_capacity]]
        edge_queue_head: Reg[queue_index_t] = 0
        edge_queue_tail: Reg[queue_index_t] = 0
        edge_queue_count: Reg[reservation_t] = 0
        edge_read_fault: Reg[uint1_t] = 0
        text_request_address: Reg[uint6_t] = 0
        text_request_valid: Reg[uint1_t] = 0
        issued_edge: uint9_t = edge_request_address
        issued_edge_valid: uint1_t = edge_request_valid
        response_due: uint1_t = edge_response_due
        read_cursor: uint9_t = edge_cursor
        remaining_edges: uint10_t = edge_remaining
        raw_edge: uint64_t = edge_raw
        raw_edge_valid: uint1_t = edge_raw_valid
        raw_edge_good: uint1_t = edge_raw_good
        checked_edge: uint25_t = edge_checked
        checked_edge_valid: uint1_t = edge_checked_valid
        checked_edge_match: uint1_t = edge_checked_match
        reservations: reservation_t = edge_reservations
        queue_head: queue_index_t = edge_queue_head
        queue_tail: queue_index_t = edge_queue_tail
        queue_count: reservation_t = edge_queue_count
        queued_edge: uint25_t = edge_queue[queue_head]
        issued_text: uint6_t = text_request_address
        issued_text_valid: uint1_t = text_request_valid
        # Banked endpoint sweep and span resolver have independent progress.
        # A snapshot is immutable until the resolver accepts it.
        sweep_x: Reg[uint11_t] = 0
        sweep_finished: Reg[uint1_t] = 0
        span_pending: Reg[uint1_t] = 0
        span_left: Reg[uint11_t] = 0
        span_right: Reg[uint11_t] = 0
        span_solid_snapshot: Reg[uint64_t] = 0
        span_text_snapshot: Reg[uint64_t] = 0
        resolving_solids: Reg[uint64_t] = 0
        resolving_texts: Reg[uint64_t] = 0
        phase: Reg[uint5_t] = 0
        target: Reg[uint11_t] = 0
        clearing: Reg[uint6_t] = 0
        edge: Reg[uint25_t] = 0
        boundary: Reg[uint11_t] = 0
        frontier: Reg[uint11_t] = 0
        last: Reg[uint1_t] = 0
        solid_mask: Reg[uint64_t] = 1
        text_mask: Reg[uint64_t] = 0
        new_count: Reg[uint9_t] = 0
        solid_group: Reg[uint3_t] = 0
        text_group: Reg[uint3_t] = 0
        text_present: Reg[uint1_t] = 0
        solid_layer: Reg[uint6_t] = 0
        selected: Reg[uint6_t] = 0
        descriptor: Reg[uint72_t] = 0
        logical_y: Reg[uint12_t] = 0
        skip: Reg[uint11_t] = 0
        command: Reg[x_command_t]
        held: Reg[x_command_t]
        held_length: Reg[uint11_t] = 0
        held_style: Reg[uint13_t] = 0
        held_valid: Reg[uint1_t] = 0
        command_style: Reg[uint13_t] = 0
        matching_style: Reg[uint1_t] = 0
        merged_length: Reg[uint11_t] = 0
        advance_frontier: Reg[uint1_t] = 0
        fault: Reg[uint1_t] = 0
        kind: Reg[uint4_t] = 0
        old_kind: uint4_t = kind
        state: uint5_t = phase
        saved_command: x_command_t = command
        saved_held: x_command_t = held
        saved_read_fault: uint1_t = edge_read_fault
        saved_fault: uint1_t = fault | saved_read_fault
        saved_edge: uint25_t = edge
        saved_descriptor: uint72_t = descriptor
        saved_boundary: uint11_t = boundary
        saved_frontier: uint11_t = frontier
        saved_last: uint1_t = last
        enabled: uint1_t = (~start) & (~cancel) & (~upload.enable)
        valid: uint1_t = ((state == 13) | (state == 14) | (state == 15)) & enabled
        done: uint1_t = (state == 16) & enabled
        output: x_command_t = saved_held
        output.length = held_length
        if state == 14:
            output = x_command_t(op=END, length=0, layer=0, background=0,
                text_start=0, text_end=0, text_width=0, skip=0, row_y=0)
        retire: uint1_t = 0
        palette: uint6_t = edge[16:11]
        write_count: uint1_t = (state == 1) | (state == 6)
        count_address: uint6_t = palette
        count_data: uint9_t = new_count
        if state == 1:
            count_address = clearing
            count_data = 0
        # Each issued read reserves an active-record slot until its Y test
        # rejects it or the interpreter takes the record. Reservation
        # capacity includes every pipeline stage as well as occupied slots.
        banked_path: uint1_t = uint1_t(source_is_banked)
        sweep_front: uint11_t = sweep_x
        sweep_done: uint1_t = sweep_finished
        pending_span: uint1_t = span_pending
        pending_left: uint11_t = span_left
        pending_right: uint11_t = span_right
        pending_solids: uint64_t = span_solid_snapshot
        pending_texts: uint64_t = span_text_snapshot
        resolved = resolve_span(span_snapshot_t(left=pending_left,right=pending_right,
            solids=pending_solids,texts=pending_texts),pending_span,sweep_done & (~pending_span),
            target,enabled & (state != 0),start | cancel | upload.enable,take,
            upload.index[5:0],upload.data,upload.enable & upload.kind)
        snapshot_take: uint1_t = banked_path & pending_span & resolved.ready & enabled
        snapshot_room: uint1_t = (~pending_span) | snapshot_take
        next_x: uint11_t = queued_edge[10:0]
        new_boundary: uint1_t = next_x > sweep_front
        in_range: uint1_t = (next_x >= sweep_front) & (next_x <= 1920)
        take_edge: uint1_t = (state == 2) & (queue_count != 0) & enabled
        if banked_path:
            # Equal-X updates need no snapshot capacity. A distinct boundary
            # waits only if the independent snapshot slot is occupied.
            take_edge = enabled & (state != 0) & (state != 16) & (~sweep_done) & (queue_count != 0) & ((~new_boundary) | snapshot_room)
        keep_edge: uint1_t = checked_edge_valid & checked_edge_match & enabled
        drop_edge: uint1_t = checked_edge_valid & (~checked_edge_match) & enabled
        room: uint1_t = (reservations < queue_capacity) | take_edge | drop_edge
        request_edge: uint1_t = enabled & (state != 0) & (remaining_edges != 0) & room
        edge_request_address = read_cursor
        edge_request_valid = request_edge
        edge_response_due = issued_edge_valid & enabled
        text_request_address = selected
        text_request_valid = state == 9
        e = read_source(upload, issued_edge, issued_edge_valid, response,
            target, target_frame, target_generation)
        t = legacy_text(upload.index[5:0], upload.data, upload.enable & upload.kind,
            issued_text, issued_text_valid)
        old_count: uint9_t = legacy_count(count_address,count_data,write_count & enabled,
            palette,(state == 4) & (~edge[18]) & enabled)
        # Capture the pre-update masks on a boundary transition, and apply
        # that endpoint on the same edge. Subsequent updates cannot alter the
        # snapshot owned by the resolver. No full-row span store is required.
        overlap = streaming_overlap(start & banked_path,
            banked_path & take_edge & in_range,queued_edge)
        span_solids: uint64_t = solid_mask
        span_texts: uint64_t = text_mask
        if banked_path:
            span_solids = resolving_solids
            span_texts = resolving_texts
        if banked_path:
            if start | (~enabled):
                sweep_x = 0
                sweep_finished = 0
                span_pending = 0
            elif state != 0:
                if snapshot_take:
                    span_pending = 0
                if take_edge:
                    if not in_range:
                        fault = 1
                        if not saved_fault:
                            kind = 10
                    elif new_boundary:
                        span_left = sweep_front
                        span_right = next_x
                        span_solid_snapshot = overlap.solids
                        span_text_snapshot = overlap.texts
                        span_pending = 1
                        sweep_x = next_x
                elif (~sweep_done) & (remaining_edges == 0) & (reservations == 0):
                    # The final implicit background interval is handled like
                    # an ordinary snapshot. Never generate a zero-width span.
                    if (overlap.solids != 1) | (overlap.texts != 0):
                        fault = 1
                        if not saved_fault:
                            kind = 11
                    if sweep_front == 1920:
                        sweep_finished = 1
                    elif snapshot_room:
                        span_left = sweep_front
                        span_right = 1920
                        span_solid_snapshot = overlap.solids
                        span_text_snapshot = overlap.texts
                        span_pending = 1
                        sweep_finished = 1
        if request_edge:
            edge_cursor = read_cursor + 1
            edge_remaining = remaining_edges - 1
        # Capture raw RAM data first. The next stage evaluates the Y lifetime
        # and drops the lifetime fields before queueing active endpoints.
        edge_raw_valid = response_due & enabled
        edge_checked_valid = raw_edge_valid & enabled
        if response_due & enabled:
            edge_raw = e.data
            edge_raw_good = e.valid
            if not e.valid:
                edge_read_fault = 1
        if raw_edge_valid & enabled:
            edge_checked = raw_edge[24:0]
            edge_checked_match = raw_edge_good & (uint1_t(source_is_banked) | ((target >= raw_edge[35:25]) & (target < raw_edge[46:36])))
        if not enabled:
            # A physical read already issued can still return. The local
            # request and check tokens have been cleared, so it cannot push.
            edge_reservations = 0
            edge_queue_head = 0
            edge_queue_tail = 0
            edge_queue_count = 0
        else:
            edge_reservations = reservations + reservation_t(request_edge) - reservation_t(take_edge) - reservation_t(drop_edge)
            if keep_edge:
                edge_queue[queue_tail] = checked_edge
                edge_queue_tail = queue_tail + 1
            if take_edge:
                edge_queue_head = queue_head + 1
            edge_queue_count = queue_count + reservation_t(keep_edge) - reservation_t(take_edge)
        if start:
            edge_cursor = 0
            edge_remaining = edge_count
            edge_read_fault = 0
        # Advance after the merge/replace decision has registered. The state
        # entered on retirement uses the current edge or drains the final span
        # and does not read frontier. The next span sees the updated value.
        if start:
            frontier = 0
        elif advance_frontier & (~banked_path):
            frontier = saved_boundary
        if start:
            phase = 1
            if uint1_t(source_is_banked):
                phase = 2
            target = row
            target_frame = frame
            target_generation = generation
            clearing = 0
            boundary = 0
            solid_mask = 1
            text_mask = 0
            last = 0
            fault = (edge_count > 512) | ((~uint1_t(source_is_banked)) & (edge_count > 510))
            held_valid = 0
            kind = 3
        elif cancel | upload.enable:
            phase = 0
        elif state == 1:
            if clearing == 63:
                phase = 2
            clearing = clearing + 1
        elif state == 2:
            if banked_path:
                # The independent resolver owns command ordering, coalescing
                # and END. Its completion is the entire banked row's DONE.
                if resolved.done:
                    phase = 0
            elif take_edge:
                edge = queued_edge
                phase = 17
            elif (remaining_edges == 0) & (reservations == 0):
                if saved_frontier < 1920:
                    boundary = 1920
                    last = 1
                    phase = 7
                else:
                    phase = 13
        elif state == 17:
            if saved_edge[10:0] > saved_frontier:
                boundary = saved_edge[10:0]
                last = 0
                phase = 7
            else:
                phase = 4
        elif state == 4:
            if uint1_t(source_is_banked):
                phase = 2
            elif edge[18]:
                bit: uint64_t = uint64_t(1) << uint6_t(edge[24:19])
                if edge[17]:
                    if (text_mask & bit) != 0:
                        fault = 1
                    text_mask = text_mask | bit
                else:
                    if (text_mask & bit) == 0:
                        fault = 1
                    text_mask = text_mask & (~bit)
                phase = 2
            else:
                phase = 5
        elif state == 5:
            count: uint9_t = old_count
            bit: uint64_t = uint64_t(1) << palette
            if edge[17]:
                new_count = count + 1
                if count == 0:
                    solid_mask = solid_mask | bit
                if count == 256:
                    fault = 1
            else:
                new_count = count - 1
                if count == 1:
                    solid_mask = solid_mask & (~bit)
                if count == 0:
                    fault = 1
            phase = 6
        elif state == 6:
            phase = 2
        elif state == 7:
            solid_group = highest8(groups(span_solids))
            text_group = highest8(groups(span_texts))
            text_present = span_texts != 0
            phase = 8
        elif state == 8:
            solid_layer = (uint6_t(solid_group) << 3) | uint6_t(highest8(uint8_t(span_solids >> (uint6_t(solid_group) << 3))))
            selected = (uint6_t(text_group) << 3) | uint6_t(highest8(uint8_t(span_texts >> (uint6_t(text_group) << 3))))
            if text_present:
                phase = 9
            else:
                command = x_command_t(op=SOLID, length=saved_boundary-saved_frontier,
                    layer=solid_layer, background=0, text_start=0, text_end=0,
                    text_width=0, skip=0, row_y=0, paint_x=saved_frontier)
                phase = 12
        elif state == 9:
            phase = 10
        elif state == 10:
            if t.valid:
                descriptor = t.data
                phase = 18
        elif state == 18:
            word: uint72_t = saved_descriptor
            if word[66:61] <= solid_layer:
                command = x_command_t(op=SOLID, length=saved_boundary-saved_frontier,
                    layer=solid_layer, background=0, text_start=0, text_end=0,
                    text_width=0, skip=0, row_y=0, paint_x=saved_frontier)
                phase = 12
            else:
                difference: int14_t = int14_t(target) - int14_t(int13_t(word[60:48]))
                offset: int14_t = int14_t(saved_frontier) - int14_t(int13_t(word[36:24]))
                logical_y = uint12_t(difference)
                skip = uint11_t(offset)
                phase = 11
                if (difference < 0) | (difference >= 32) | (offset < 0) | (offset > 1920):
                    fault = 1
        elif state == 11:
            issue_x: uint11_t = 0
            if saved_frontier >= TEXT_LEAD:
                issue_x = saved_frontier - TEXT_LEAD
            command = x_command_t(op=TEXT, length=saved_boundary-saved_frontier,
                layer=saved_descriptor[66:61], background=solid_layer,
                text_start=saved_descriptor[11:0], text_end=saved_descriptor[23:12],
                text_width=saved_descriptor[47:37], skip=skip, row_y=logical_y,
                paint_x=saved_frontier, issue_x=issue_x)
            phase = 12
        elif state == 12:
            # On a fixed row the descriptor index determines the source,
            # layer, row and origin. Adjacent spans from that descriptor have
            # consecutive skip coordinates. Only the background can differ.
            style: uint13_t = uint13_t(saved_command.layer)
            if saved_command.op == TEXT:
                style = uint13_t(1 << 12) | (uint13_t(selected) << 6) | uint13_t(saved_command.background)
            command_style = style
            matching_style = held_style == style
            merged_length = held_length + saved_command.length
            phase = 19
        elif state == 19:
            if not held_valid:
                held = saved_command
                held_length = saved_command.length
                held_style = command_style
                held_valid = 1
                retire = 1
            elif matching_style:
                # A merge changes only length.
                held_length = merged_length
                retire = 1
            else:
                phase = 15
        elif state == 15:
            if take:
                held = saved_command
                held_length = saved_command.length
                held_style = command_style
                retire = 1
        elif state == 13:
            if take:
                held_valid = 0
                phase = 14
        elif state == 14:
            if take:
                phase = 16
        elif state == 16:
            phase = 0
        if overlap.error:
            fault = 1
            if not saved_fault:
                kind = 12
        advance_frontier = retire
        if retire:
            if banked_path:
                phase = 2
            elif saved_last:
                phase = 13
            else:
                phase = 4
        report_kind: uint4_t = 0
        if saved_fault:
            report_kind = old_kind
            if saved_read_fault:
                report_kind = 9
        elif resolved.error:
            report_kind = resolved.fault_kind
        result: y_command_t = y_command_t(valid=valid, command=output, done=done, error=saved_fault,fault_kind=report_kind)
        if banked_path:
            result = y_command_t(valid=resolved.valid,command=resolved.command,
                done=resolved.done,error=saved_fault | resolved.error,fault_kind=report_kind)
        return bank_y_status_t(output=result,read=issued_edge_valid & enabled,address=issued_edge)
    if banked:
        return produce

    @hw_func
    def legacy(row: uint11_t, edge_count: uint10_t, upload: y_upload_t,
               start: uint1_t, cancel: uint1_t, take: uint1_t) -> y_command_t:
        result = produce(row, edge_count, upload, start, cancel, take, 0, 0,
            bank_edge_response_t(valid=0, key=0, row=0, frame=0, generation=0))
        return result.output
    return legacy
