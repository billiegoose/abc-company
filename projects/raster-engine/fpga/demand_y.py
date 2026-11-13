# pyright: reportInvalidTypeForm=none
"""Span-level Y interpreter for persistent RD02 nodes.

Walk X-sorted endpoints and maintain solid counts plus text ownership bits.
The selected text remains an executable raw-pointer command. No font access,
glyph allocation, pixel sweep or per-pixel layer reduction occurs here.
Y lifetimes insert/remove nodes; row N is the current row minus node origin.
"""
from pypeline import *
from ram import make_ram
from fpga.demand_x import x_command_t, SOLID, TEXT, END
from fpga.demand_words import make_words64, make_words72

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
        text_request_address: Reg[uint6_t] = 0
        text_request_valid: Reg[uint1_t] = 0
        issued_edge: uint9_t = edge_request_address
        issued_edge_valid: uint1_t = edge_request_valid
        issued_text: uint6_t = text_request_address
        issued_text_valid: uint1_t = text_request_valid
        phase: Reg[uint5_t] = 0
        target: Reg[uint11_t] = 0
        pointer: Reg[uint9_t] = 0
        clearing: Reg[uint6_t] = 0
        edge: Reg[uint64_t] = 0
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
        held_valid: Reg[uint1_t] = 0
        fault: Reg[uint1_t] = 0
        state: uint5_t = phase
        saved_command: x_command_t = command
        saved_held: x_command_t = held
        saved_fault: uint1_t = fault
        saved_edge: uint64_t = edge
        saved_descriptor: uint72_t = descriptor
        saved_boundary: uint11_t = boundary
        saved_last: uint1_t = last
        enabled: uint1_t = (~start) & (~cancel) & (~upload.enable)
        valid: uint1_t = ((state == 13) | (state == 14) | (state == 15)) & enabled
        done: uint1_t = (state == 16) & enabled
        output: x_command_t = saved_held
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
        edge_request_address = pointer
        edge_request_valid = (state == 2) & (uint10_t(pointer) < edge_count)
        text_request_address = selected
        text_request_valid = state == 9
        e = endpoints(upload.index, uint64_t(upload.data), upload.enable & (~upload.kind),
            issued_edge, issued_edge_valid)
        t = sources(upload.index[5:0], upload.data, upload.enable & upload.kind,
            issued_text, issued_text_valid)
        c = counts(counts.p0_in_t(addr=count_address, wr_data=count_data,
            wr_en=write_count & enabled, valid=write_count & enabled),
            counts.p1_in_t(addr=palette, valid=(state == 4) & (~edge[18]) & enabled))
        if start:
            phase = 1
            target = row
            clearing = 0
            pointer = 0
            frontier = 0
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
            if uint10_t(pointer) < edge_count:
                phase = 3
            elif frontier < 1920:
                boundary = 1920
                last = 1
                phase = 7
            else:
                phase = 13
        elif state == 3:
            # Terminate the physical RAM output before bounds/state logic.
            if e.valid:
                edge = e.data
                phase = 17
        elif state == 17:
            word: uint64_t = saved_edge
            if (target >= word[35:25]) & (target < word[46:36]):
                if word[10:0] > frontier:
                    boundary = word[10:0]
                    last = 0
                    phase = 7
                else:
                    phase = 4
            else:
                pointer = pointer + 1
                phase = 2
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
                pointer = pointer + 1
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
            pointer = pointer + 1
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
                command = x_command_t(op=SOLID, length=saved_boundary-frontier,
                    layer=solid_layer, background=0, text_start=0, text_end=0,
                    text_width=0, skip=0, row_y=0)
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
                command = x_command_t(op=SOLID, length=saved_boundary-frontier,
                    layer=solid_layer, background=0, text_start=0, text_end=0,
                    text_width=0, skip=0, row_y=0)
                phase = 12
            else:
                difference: int14_t = int14_t(target) - int14_t(int13_t(word[60:48]))
                offset: int14_t = int14_t(frontier) - int14_t(int13_t(word[36:24]))
                logical_y = uint12_t(difference)
                skip = uint11_t(offset)
                phase = 11
                if (difference < 0) | (difference > 4095) | (offset < 0) | (offset > 1920):
                    fault = 1
        elif state == 11:
            command = x_command_t(op=TEXT, length=saved_boundary-frontier,
                layer=saved_descriptor[66:61], background=solid_layer,
                text_start=saved_descriptor[11:0], text_end=saved_descriptor[23:12],
                text_width=saved_descriptor[47:37], skip=skip, row_y=logical_y)
            phase = 12
        elif state == 12:
            same: uint1_t = (saved_held.op == saved_command.op) & (saved_held.layer == saved_command.layer)
            if saved_command.op == TEXT:
                same = same & (saved_held.background == saved_command.background)
                same = same & (saved_held.text_start == saved_command.text_start) & (saved_held.text_end == saved_command.text_end)
                same = same & (saved_held.text_width == saved_command.text_width) & (saved_held.row_y == saved_command.row_y)
                same = same & ((uint12_t(saved_held.skip)+uint12_t(saved_held.length)) == uint12_t(saved_command.skip))
            if not held_valid:
                held = saved_command
                held_valid = 1
                retire = 1
            elif same:
                held = x_command_t(op=saved_held.op,
                    length=saved_held.length+saved_command.length,
                    layer=saved_held.layer, background=saved_held.background,
                    text_start=saved_held.text_start, text_end=saved_held.text_end,
                    text_width=saved_held.text_width, skip=saved_held.skip,
                    row_y=saved_held.row_y)
                retire = 1
            else:
                phase = 15
        elif state == 15:
            if take:
                held = saved_command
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
        if retire:
            frontier = saved_boundary
            if saved_last:
                phase = 13
            else:
                phase = 4
        return y_command_t(valid=valid, command=output, done=done, error=saved_fault)
    return produce
