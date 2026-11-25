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
from fpga.demand_words import make_words64, make_words72

uint25_t = make_uint_t(25)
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


def make_demand_y(image=None, shared_memory=False):
    if shared_memory:
        from fpga.demand_memory import read_edges, read_texts
        endpoints, sources = read_edges, read_texts
    else:
        endpoints = make_words64(512, None if image is None else image.edges)
        sources = make_words72(64, None if image is None else image.texts)
    counts, _ = make_ram(uint8_t, 64, ports=('w', 'r'), read_latency=1)

    @hw_func
    def produce(row: uint11_t, edge_count: uint10_t, upload: y_upload_t,
                start: uint1_t, cancel: uint1_t, take: uint1_t) -> y_command_t:
        edge_request_address: Reg[uint9_t] = 0
        edge_request_valid: Reg[uint1_t] = 0
        edge_response_due: Reg[uint1_t] = 0
        edge_cursor: Reg[uint9_t] = 0
        edge_remaining: Reg[uint9_t] = 0
        edge_raw: Reg[uint64_t] = 0
        edge_raw_valid: Reg[uint1_t] = 0
        edge_raw_good: Reg[uint1_t] = 0
        edge_checked: Reg[uint25_t] = 0
        edge_checked_valid: Reg[uint1_t] = 0
        edge_checked_match: Reg[uint1_t] = 0
        edge_reservations: Reg[uint3_t] = 0
        edge_queue: Reg[uint25_t[4]]
        edge_queue_head: Reg[uint2_t] = 0
        edge_queue_tail: Reg[uint2_t] = 0
        edge_queue_count: Reg[uint3_t] = 0
        edge_read_fault: Reg[uint1_t] = 0
        text_request_address: Reg[uint6_t] = 0
        text_request_valid: Reg[uint1_t] = 0
        issued_edge: uint9_t = edge_request_address
        issued_edge_valid: uint1_t = edge_request_valid
        response_due: uint1_t = edge_response_due
        read_cursor: uint9_t = edge_cursor
        remaining_edges: uint9_t = edge_remaining
        raw_edge: uint64_t = edge_raw
        raw_edge_valid: uint1_t = edge_raw_valid
        raw_edge_good: uint1_t = edge_raw_good
        checked_edge: uint25_t = edge_checked
        checked_edge_valid: uint1_t = edge_checked_valid
        checked_edge_match: uint1_t = edge_checked_match
        reservations: uint3_t = edge_reservations
        queue_head: uint2_t = edge_queue_head
        queue_tail: uint2_t = edge_queue_tail
        queue_count: uint3_t = edge_queue_count
        queued_edge: uint25_t = edge_queue[queue_head]
        issued_text: uint6_t = text_request_address
        issued_text_valid: uint1_t = text_request_valid
        phase: Reg[uint5_t] = 0
        target: Reg[uint11_t] = 0
        clearing: Reg[uint6_t] = 0
        edge: Reg[uint25_t] = 0
        boundary: Reg[uint11_t] = 0
        frontier: Reg[uint11_t] = 0
        last: Reg[uint1_t] = 0
        solid_mask: Reg[uint64_t] = 1
        text_mask: Reg[uint64_t] = 0
        new_count: Reg[uint8_t] = 0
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
        state: uint5_t = phase
        saved_command: x_command_t = command
        saved_held: x_command_t = held
        saved_fault: uint1_t = fault | edge_read_fault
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
        count_data: uint8_t = new_count
        if state == 1:
            count_address = clearing
            count_data = 0
        # Each issued read reserves an active-record slot until its Y test
        # rejects it or the interpreter takes the record. With four slots,
        # requests can run every clock through stretches of inactive edges.
        take_edge: uint1_t = (state == 2) & (queue_count != 0) & enabled
        keep_edge: uint1_t = checked_edge_valid & checked_edge_match & enabled
        drop_edge: uint1_t = checked_edge_valid & (~checked_edge_match) & enabled
        room: uint1_t = (reservations < 4) | take_edge | drop_edge
        request_edge: uint1_t = enabled & (state != 0) & (remaining_edges != 0) & room
        edge_request_address = read_cursor
        edge_request_valid = request_edge
        edge_response_due = issued_edge_valid & enabled
        text_request_address = selected
        text_request_valid = state == 9
        e = endpoints(upload.index, uint64_t(upload.data), upload.enable & (~upload.kind),
            issued_edge, issued_edge_valid)
        t = sources(upload.index[5:0], upload.data, upload.enable & upload.kind,
            issued_text, issued_text_valid)
        c = counts(counts.p0_in_t(addr=count_address, wr_data=count_data,
            wr_en=write_count & enabled, valid=write_count & enabled),
            counts.p1_in_t(addr=palette, valid=(state == 4) & (~edge[18]) & enabled))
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
            edge_checked_match = raw_edge_good & (target >= raw_edge[35:25]) & (target < raw_edge[46:36])
        if not enabled:
            # A physical read already issued can still return. The local
            # request and check tokens have been cleared, so it cannot push.
            edge_reservations = 0
            edge_queue_head = 0
            edge_queue_tail = 0
            edge_queue_count = 0
        else:
            edge_reservations = reservations + uint3_t(request_edge) - uint3_t(take_edge) - uint3_t(drop_edge)
            if keep_edge:
                edge_queue[queue_tail] = checked_edge
                edge_queue_tail = queue_tail + 1
            if take_edge:
                edge_queue_head = queue_head + 1
            edge_queue_count = queue_count + uint3_t(keep_edge) - uint3_t(take_edge)
        if start:
            edge_cursor = 0
            edge_remaining = uint9_t(edge_count)
            edge_read_fault = 0
        # Advance after the merge/replace decision has registered. The state
        # entered on retirement uses the current edge or drains the final span
        # and does not read frontier. The next span sees the updated value.
        if start:
            frontier = 0
        elif advance_frontier:
            frontier = saved_boundary
        if start:
            phase = 1
            target = row
            clearing = 0
            boundary = 0
            solid_mask = 1
            text_mask = 0
            last = 0
            fault = edge_count > 510
            held_valid = 0
        elif cancel | upload.enable:
            phase = 0
        elif state == 1:
            if clearing == 63:
                phase = 2
            clearing = clearing + 1
        elif state == 2:
            if take_edge:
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
            if edge[18]:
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
            count: uint8_t = c.p1.rd_data
            bit: uint64_t = uint64_t(1) << palette
            if edge[17]:
                new_count = count + 1
                if count == 0:
                    solid_mask = solid_mask | bit
                if count == 255:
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
            solid_group = highest8(groups(solid_mask))
            text_group = highest8(groups(text_mask))
            text_present = text_mask != 0
            phase = 8
        elif state == 8:
            solid_layer = (uint6_t(solid_group) << 3) | uint6_t(highest8(uint8_t(solid_mask >> (uint6_t(solid_group) << 3))))
            selected = (uint6_t(text_group) << 3) | uint6_t(highest8(uint8_t(text_mask >> (uint6_t(text_group) << 3))))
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
        advance_frontier = retire
        if retire:
            if saved_last:
                phase = 13
            else:
                phase = 4
        return y_command_t(valid=valid, command=output, done=done, error=saved_fault)
    return produce
