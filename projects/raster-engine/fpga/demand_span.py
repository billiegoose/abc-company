# pyright: reportInvalidTypeForm=none
"""Ordered elastic span resolution with reserved synchronous read responses.

A span moves through group priority, lane priority, descriptor issue and
command construction. Four command slots include all reserved responses.
Adjacent commands coalesce in a single held register. No stage retains a
reference to mutable sweep state, and no full-row span buffer is needed.
"""
from pypeline import *
from fpga.demand_x import x_command_t, SOLID, TEXT, END, TEXT_LEAD
from fpga.demand_words import uint72_t

uint13_t = make_uint_t(13)
int14_t = make_int_t(14)


@struct
class span_snapshot_t(NamedTuple):
    left: uint11_t
    right: uint11_t
    solids: uint64_t
    texts: uint64_t


@struct
class span_group_t(NamedTuple):
    span: span_snapshot_t
    solid_group: uint3_t
    text_group: uint3_t
    has_text: uint1_t


@struct
class span_selected_t(NamedTuple):
    left: uint11_t
    right: uint11_t
    layer: uint6_t
    source: uint6_t
    has_text: uint1_t


@struct
class span_resolver_t(NamedTuple):
    ready: uint1_t
    valid: uint1_t
    command: x_command_t
    done: uint1_t
    error: uint1_t
    fault_kind: uint4_t


@hw_func
def priority8(bits: uint8_t) -> uint3_t:
    result: uint3_t = 0
    for i in range(8):
        if bits[i]:
            result = uint3_t(i)
    return result


@hw_func
def span_groups(mask: uint64_t) -> uint8_t:
    result: uint8_t = 0
    for i in range(8):
        result = result | (uint8_t(uint8_t(mask >> (8*i)) != 0) << i)
    return result


def make_span_resolver(sources):
    @hw_func
    def resolve(span: span_snapshot_t, valid: uint1_t, finished: uint1_t,
                row: uint11_t, active: uint1_t, reset: uint1_t, take: uint1_t,
                upload_address: uint6_t, upload_data: uint72_t,
                upload_enable: uint1_t) -> span_resolver_t:
        group_data: Reg[span_group_t]
        group_valid: Reg[uint1_t] = 0
        selected_data: Reg[span_selected_t]
        selected_valid: Reg[uint1_t] = 0
        pending_data: Reg[span_selected_t]
        pending_valid: Reg[uint1_t] = 0
        commands: Reg[x_command_t[4]]
        styles: Reg[uint13_t[4]]
        head: Reg[uint2_t] = 0
        tail: Reg[uint2_t] = 0
        count: Reg[uint3_t] = 0
        held: Reg[x_command_t]
        held_length: Reg[uint11_t] = 0
        held_style: Reg[uint13_t] = 0
        held_valid: Reg[uint1_t] = 0
        terminal: Reg[uint2_t] = 0
        fault: Reg[uint1_t] = 0
        kind: Reg[uint4_t] = 0
        old_kind: uint4_t = kind
        g: span_group_t = group_data
        gv: uint1_t = group_valid
        s: span_selected_t = selected_data
        sv: uint1_t = selected_valid
        p: span_selected_t = pending_data
        pv: uint1_t = pending_valid
        h: uint2_t = head
        t: uint2_t = tail
        n: uint3_t = count
        old_held: x_command_t = held
        old_length: uint11_t = held_length
        old_style: uint13_t = held_style
        hv: uint1_t = held_valid
        state: uint2_t = terminal
        old_fault: uint1_t = fault
        enabled: uint1_t = active & (~reset) & (~upload_enable)
        next_command: x_command_t = commands[h]
        next_style: uint13_t = styles[h]
        same: uint1_t = next_style == old_style
        drained: uint1_t = finished & (~gv) & (~sv) & (~pv) & (n == 0)
        different: uint1_t = hv & (n != 0) & (~same)
        final_span: uint1_t = hv & drained
        emit: uint1_t = enabled & (state == 0) & (different | final_span)
        pop: uint1_t = enabled & (state == 0) & (n != 0) & ((~hv) | same | take)
        # The pending descriptor response owns a command slot already. A
        # simultaneous pop frees a reservation for the next issued span.
        used: uint3_t = n + uint3_t(pv)
        issue: uint1_t = enabled & sv & ((used < 4) | pop)
        move: uint1_t = enabled & gv & ((~sv) | issue)
        ready: uint1_t = enabled & (state == 0) & ((~gv) | move)
        accept: uint1_t = valid & ready
        response = sources(upload_address,upload_data,upload_enable,
                           s.source,issue & s.has_text)
        output: x_command_t = old_held
        output.length = old_length
        if state == 1:
            output = x_command_t(op=END,length=0,layer=0,background=0,
                text_start=0,text_end=0,text_width=0,skip=0,row_y=0)
        if not enabled:
            group_valid = 0
            selected_valid = 0
            pending_valid = 0
            head = 0
            tail = 0
            count = 0
            held_valid = 0
            terminal = 0
            fault = 0
            kind = 0
        else:
            if accept:
                group_data = span_group_t(span=span,
                    solid_group=priority8(span_groups(span.solids)),
                    text_group=priority8(span_groups(span.texts)),
                    has_text=span.texts != 0)
            group_valid = (gv & (~move)) | accept
            if move:
                solid: uint6_t = (uint6_t(g.solid_group) << 3) | uint6_t(priority8(uint8_t(g.span.solids >> (uint6_t(g.solid_group) << 3))))
                text: uint6_t = (uint6_t(g.text_group) << 3) | uint6_t(priority8(uint8_t(g.span.texts >> (uint6_t(g.text_group) << 3))))
                selected_data = span_selected_t(left=g.span.left,right=g.span.right,
                    layer=solid,source=text,has_text=g.has_text)
            selected_valid = (sv & (~issue)) | move
            pending_valid = issue
            if issue:
                pending_data = s
            if pv:
                # This response must retire irrespective of downstream TAKE.
                # Its slot was reserved at issue, including for solid spans.
                word: uint72_t = response.data
                command: x_command_t = x_command_t(op=SOLID,length=p.right-p.left,
                    layer=p.layer,background=0,text_start=0,text_end=0,text_width=0,
                    skip=0,row_y=0,paint_x=p.left,issue_x=0)
                style: uint13_t = uint13_t(p.layer)
                if p.has_text:
                    if not response.valid:
                        fault = 1
                        if not old_fault:
                            kind = 13
                    elif word[66:61] > p.layer:
                        difference: int14_t = int14_t(row)-int14_t(int13_t(word[60:48]))
                        offset: int14_t = int14_t(p.left)-int14_t(int13_t(word[36:24]))
                        lead: uint11_t = 0
                        if p.left >= TEXT_LEAD:
                            lead = p.left-TEXT_LEAD
                        if (difference < 0) | (difference >= 32) | (offset < 0) | (offset > 1920):
                            fault = 1
                            if not old_fault:
                                kind = 14
                        command = x_command_t(op=TEXT,length=p.right-p.left,
                            layer=word[66:61],background=p.layer,
                            text_start=word[11:0],text_end=word[23:12],
                            text_width=word[47:37],skip=uint11_t(offset),
                            row_y=uint12_t(difference),paint_x=p.left,issue_x=lead)
                        style = uint13_t(1 << 12) | (uint13_t(p.source) << 6) | uint13_t(p.layer)
                if (p.left >= p.right) | (n == 4):
                    fault = 1
                    if not old_fault:
                        kind = 15
                commands[t] = command
                styles[t] = style
                tail = t+1
            count = n+uint3_t(pv)-uint3_t(pop)
            if pop:
                head = h+1
                if hv & same:
                    held_length = old_length+next_command.length
                else:
                    held = next_command
                    held_length = next_command.length
                    held_style = next_style
                    held_valid = 1
            elif final_span & take & (state == 0):
                held_valid = 0
                terminal = 1
            elif drained & (~hv) & (state == 0):
                # A valid viewport always produces at least one span.
                fault = 1
                if not old_fault:
                    kind = 15
                terminal = 1
            elif (state == 1) & take:
                terminal = 2
        return span_resolver_t(ready=ready,valid=emit | ((state == 1) & enabled),
            command=output,done=(state == 2) & enabled,error=old_fault & enabled,fault_kind=old_kind)
    return resolve
