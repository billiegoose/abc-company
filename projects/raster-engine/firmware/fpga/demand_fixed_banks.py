# pyright: reportInvalidTypeForm=none
"""Fixed-radius frontier builder with independently readable endpoint banks."""
from pypeline import *
from hardware.font_v2.types import packed_font_config_t
from fpga.demand_compile import HEIGHT
from fpga.demand_loader import demand_load_t
from firmware.fpga.demand_fixed_profile import INSETS, MAX_LEFT_STEP
from fpga.demand_producer import make_demand_producer
from fpga.demand_x import x_pixels_t
from fpga.demand_y import bank_edge_response_t, y_upload_t
from firmware.fpga.endpoint_frontier import END_OF_ROW, make_endpoint_frontier, frontier_request_t
from fpga.demand_curve_layout import RDC1_CURVES, RDC2_CURVES
from fpga.endpoint_sort import uint56_t
from fpga.geometry_memory import make_data_ram
from fpga.demand_entrant_boot import make_runtime_entrant_ram
from fpga.demand_curve_check import make_curve_check

PROFILE_WORD = sum(inset << (3*i) for i, inset in enumerate(INSETS))
LOW_FIELDS = (1 << 45) - 1


@hw_func
def fixed_inset(row: uint11_t, top: uint11_t, bottom: uint11_t) -> uint3_t:
    upper: uint11_t = row - top
    lower: uint11_t = bottom - 1 - row
    distance: uint11_t = upper
    if lower < upper:
        distance = lower
    shift: uint5_t = (uint5_t(uint3_t(distance)) << 1) + uint5_t(uint3_t(distance))
    inset: uint3_t = 0
    if distance < 8:
        inset = uint3_t(uint24_t(PROFILE_WORD) >> shift)
    return inset


@struct
class fixed_banks_status_t(NamedTuple):
    done: uint1_t
    row: uint11_t
    count: uint10_t
    fault: uint1_t
    response: bank_edge_response_t
    curve_ready: uint1_t
    curve_error: uint1_t


def make_fixed_banks(entrants, curve_deltas=None, left_step=MAX_LEFT_STEP, *, runtime=False, curve_runtime=False, curve_verify_words=None, entrant_source=None, curve_layout=RDC1_CURVES):
    if curve_layout not in (RDC1_CURVES, RDC2_CURVES):
        raise ValueError('unsupported curve layout')
    if curve_layout == RDC2_CURVES and curve_runtime and curve_verify_words is None:
        raise ValueError('RDC2 isolated curve initialization requires verification')
    if curve_layout == RDC2_CURVES and left_step != curve_layout.max_left_step:
        raise ValueError('RDC2 requires its certified successor movement bound')
    span = curve_layout.profile_span
    shift = (span-1).bit_length()
    addr_t = make_uint_t(shift+5)
    distance_t = make_uint_t(shift)
    delta_t = make_uint_t(curve_layout.delta_bits)
    endpoint_frontier = make_endpoint_frontier(curve_layout.pending_capacity)
    if entrant_source is not None:
        entry = entrant_source
    elif runtime:
        assert entrants is None
        entry = make_runtime_entrant_ram()
    else:
        entry, _ = make_data_ram(uint56_t, 512, ports=('rw',), init=entrants)
    a, _ = make_data_ram(uint56_t, 512, ports=('rw', 'r'))
    b, _ = make_data_ram(uint56_t, 512, ports=('rw', 'r'))
    entry_count = len(entrants or ())
    writable = int(runtime)
    curve_writable = int(runtime or curve_runtime)
    use_curves = int(curve_writable or curve_deltas is not None)
    use_fixed = 1 - use_curves
    verify_curves = int(curve_verify_words is not None)
    if verify_curves and not curve_runtime:
        raise ValueError("startup verification requires curve-only initialization")
    check = make_curve_check(curve_verify_words or (), layout=curve_layout)
    curve_rom, _ = make_data_ram(delta_t, curve_layout.words, ports=('rw', 'r'), init=curve_deltas)

    @hw_func
    def banks(start: uint1_t, target: uint11_t, source_count: uint10_t,
              read: uint1_t, address: uint9_t, owner: uint11_t, assets: demand_load_t) -> fixed_banks_status_t:
        # States 2–7 are one certified successor step. Scene profiles insert
        # state 8 after the BRAM lookup at state 4 to apply its response.
        phase: Reg[uint4_t] = 0
        row: Reg[uint11_t] = 0
        limit: Reg[uint10_t] = 0
        cursor: Reg[uint10_t] = 0
        pending: Reg[uint1_t] = 0
        written: Reg[uint10_t] = 0
        next_entry: Reg[uint10_t] = 0
        response_row: Reg[uint11_t] = 0
        bad: Reg[uint1_t] = 0
        prior_word: Reg[uint56_t] = 0
        has_prior: Reg[uint1_t] = 0
        entrant_word: Reg[uint56_t] = 0
        entrant_ready: Reg[uint1_t] = 0
        arrival: Reg[uint56_t] = 0
        arrival_kept: Reg[uint1_t] = 0
        arrival_floor: Reg[uint12_t] = 0
        outgoing: Reg[uint56_t] = 0
        queued_write: Reg[uint1_t] = 0
        finished: Reg[uint1_t] = 0
        upper_near: Reg[uint1_t] = 0
        lower_near: Reg[uint1_t] = 0
        state: uint4_t = phase
        destination: uint1_t = uint1_t(row)
        old_row: uint11_t = row
        index: uint10_t = next_entry
        count: uint10_t = written
        reply_row: uint11_t = response_row
        prior: uint56_t = prior_word
        have_prior: uint1_t = has_prior
        output_key: uint56_t = outgoing
        fault: uint1_t = bad
        done: uint1_t = (state == 7) & finished & (~fault)
        issue: uint1_t = (state == 2) & (cursor < limit)
        write: uint1_t = (state == 7) & queued_write & (~fault)
        address_a: uint9_t = uint9_t(cursor)
        address_b: uint9_t = uint9_t(written)
        if not destination:
            address_a = uint9_t(written)
            address_b = uint9_t(cursor)
        data_a: uint56_t = 0
        data_b: uint56_t = 0
        if destination:
            data_b = output_key
        else:
            data_a = output_key
        ar = a(a.p0_in_t(addr=address_a, wr_data=data_a, wr_en=write & (~destination),
                         valid=(write & (~destination)) | (issue & destination)),
               a.p1_in_t(addr=address, valid=read & (~uint1_t(owner))))
        br = b(b.p0_in_t(addr=address_b, wr_data=data_b, wr_en=write & destination,
                         valid=(write & destination) | (issue & (~destination))),
               b.p1_in_t(addr=address, valid=read & uint1_t(owner)))
        entry_address: uint9_t = uint9_t(index)
        total_entries: uint10_t = uint10_t(entry_count)
        entry_write: uint1_t = uint1_t(writable) & assets.edge_write
        if uint1_t(writable):
            total_entries = assets.edge_count
        if entry_write:
            entry_address = uint9_t(assets.index)
        er = entry(entry.p0_in_t(addr=entry_address, valid=1,
            wr_en=entry_write, wr_data=uint56_t(assets.data)))
        returned: uint56_t = br.p0.rd_data
        valid: uint1_t = br.p0.valid
        if destination:
            returned = ar.p0.rd_data
            valid = ar.p0.valid
        response = bank_edge_response_t(valid=ar.p1.valid, key=ar.p1.rd_data,
                                         row=reply_row, frame=0, generation=0)
        if uint1_t(reply_row):
            response = bank_edge_response_t(valid=br.p1.valid, key=br.p1.rd_data,
                                             row=reply_row, frame=0, generation=0)
        response_row = owner

        previous_x: uint11_t = prior[55:45]
        top: uint11_t = prior[32:22]
        bottom: uint11_t = prior[43:33]
        x: uint11_t = previous_x
        curve_ready: uint1_t = 1
        curve_error: uint1_t = 0
        if uint1_t(use_curves):
            above: uint11_t = old_row - top
            below: uint11_t = bottom - 1 - old_row
            pair: addr_t = addr_t(uint4_t(prior[21:16])) << (shift+1)
            lookup: uint1_t = (state == 4) & have_prior & (~prior[15])
            curve_address: addr_t = pair | addr_t(distance_t(above))
            curve_write: uint1_t = uint1_t(curve_writable) & assets.curve_write
            if curve_write:
                curve_address = addr_t(assets.index)
            check_read: Feedback[uint1_t]
            check_address: Feedback[addr_t]
            lower_address: addr_t = pair | span | addr_t(distance_t(below))
            if check_read:
                lower_address = addr_t(check_address)
            insets = curve_rom(
                curve_rom.p0_in_t(addr=curve_address, valid=lookup | curve_write,
                    wr_en=curve_write, wr_data=delta_t(assets.data)),
                curve_rom.p1_in_t(addr=lower_address, valid=lookup | check_read))
            check_read = uint1_t(0)
            check_address = addr_t(0)
            if uint1_t(verify_curves):
                checked = check(assets.ready, insets.p1.valid, insets.p1.addr, insets.p1.rd_data)
                check_read = checked.read
                check_address = checked.address
                curve_ready = checked.ready
                curve_error = checked.error
            shrink: uint11_t = 0
            grow: uint11_t = 0
            if upper_near & insets.p0.valid:
                shrink = uint11_t(insets.p0.rd_data)
            if lower_near & insets.p1.valid:
                grow = uint11_t(insets.p1.rd_data)
            if prior[44]:
                x = previous_x + grow - shrink
            else:
                x = previous_x + shrink - grow
            upper_near = above < span
            lower_near = below < span
        elif prior[16] & (~prior[15]):
            old_inset = fixed_inset(old_row - 1, top, bottom)
            new_inset = fixed_inset(old_row, top, bottom)
            if prior[44]:
                x = previous_x + uint11_t(new_inset) - uint11_t(old_inset)
            else:
                x = previous_x + uint11_t(old_inset) - uint11_t(new_inset)
        floor: uint12_t = END_OF_ROW
        if have_prior:
            floor = 0
            if previous_x >= left_step:
                floor = uint12_t(previous_x) - left_step
        sorted_step = endpoint_frontier(frontier_request_t(begin=state == 1,
            compare=(state == 5) & (~fault), apply=(state == 6) & (~fault),
            floor=arrival_floor, keep=arrival_kept, survivor=arrival,
            has_entrant=entrant_ready, entrant=entrant_word))

        if start & (state == 0):
            row = target
            limit = source_count
            cursor = 0
            written = 0
            phase = 1
            if target == 0:
                next_entry = 0
        elif state == 1:
            phase = 2
        elif state == 2:
            pending = issue
            if issue:
                cursor = cursor + 1
            phase = 3
        elif state == 3:
            prior_word = returned
            has_prior = pending & valid
            entrant_word = er.p0.rd_data
            entrant_ready = er.p0.valid & (index < total_entries) & (er.p0.rd_data[32:22] == old_row)
            if pending != valid:
                fault = 1
            phase = 4
        elif ((state == 4) & uint1_t(use_fixed)) | (state == 8):
            arrival = (uint56_t(x) << 45) | (prior & LOW_FIELDS)
            arrival_floor = floor
            arrival_kept = have_prior & (old_row < bottom)
            phase = 5
        elif state == 4:
            phase = 8
        elif state == 5:
            phase = 6
        elif state == 6:
            outgoing = sorted_step.key
            queued_write = sorted_step.write
            finished = sorted_step.done
            next_entry = index + uint10_t(sorted_step.take_entrant)
            phase = 7
        elif state == 7:
            if write:
                written = written + 1
            phase = 2
            if done | fault:
                phase = 0
        fault = fault | sorted_step.fault | (start & (state != 0))
        bad = fault
        return fixed_banks_status_t(done=done, row=old_row, count=count,
                                     fault=fault, response=response,
                                     curve_ready=curve_ready, curve_error=curve_error)
    return banks


def make_fixed_producer(image, entrants, curve_deltas=None, left_step=MAX_LEFT_STEP, *, assets_reader=None, curve_assets_reader=None,
                        curve_verify_words=None, curve_check_reporter=None, descriptor_source=None, entrant_source=None, curve_layout=RDC1_CURVES):
    runtime = assets_reader is not None
    if runtime and curve_assets_reader is not None:
        raise ValueError("choose full-scene or curve-only loading")
    banks = make_fixed_banks(entrants, curve_deltas, left_step, runtime=runtime,
                            curve_runtime=curve_assets_reader is not None,
                            curve_verify_words=curve_verify_words, entrant_source=entrant_source, curve_layout=curve_layout)
    verify_curves = int(curve_verify_words is not None)
    if bool(verify_curves) != (curve_check_reporter is not None):
        raise ValueError('curve verification requires a status reporter')
    if curve_check_reporter is None:
        @hw_func
        def report_check(ready: uint1_t, error: uint1_t) -> uint1_t:
            return ready
    else:
        report_check = curve_check_reporter
    compose = make_demand_producer(image, packed=True, banked=True, descriptor_source=descriptor_source)
    reject_upload = int(not runtime)
    asset_source = curve_assets_reader if curve_assets_reader is not None else assets_reader
    if asset_source is None:
        @hw_func
        def read_assets(row_tag: uint11_t) -> demand_load_t:
            # Index is irrelevant because every write strobe is disabled.
            return demand_load_t(ready=0,error=0,palette_write=0,edge_write=0,
                text_write=0,codepoint_write=0,index=uint12_t(row_tag),data=0,
                edge_count=0,text_count=0,codepoint_count=0,font_layout=0,curve_write=0)
    else:
        @hw_func
        def read_assets(row_tag: uint11_t) -> demand_load_t:
            return asset_source()

    @hw_func
    def produce(row: uint11_t, edge_count: uint10_t, upload: y_upload_t,
                config: packed_font_config_t, ready: uint1_t,
                text: uint24_t, font_a: uint36_t, font_b: uint36_t,
                start: uint1_t, cancel: uint1_t, take: uint1_t) -> x_pixels_t:
        priming: Reg[uint1_t] = 0
        prepared: Reg[uint1_t] = 0
        prepared_row: Reg[uint11_t] = 0
        prepared_count: Reg[uint10_t] = 0
        composing: Reg[uint1_t] = 0
        owner: Reg[uint11_t] = 0
        owner_count: Reg[uint10_t] = 0
        fault: Reg[uint1_t] = 0
        old_fault: uint1_t = fault
        first_kind: Reg[uint4_t] = 0
        current_row: uint11_t = owner
        current_count: uint10_t = owner_count
        bootstrap: uint1_t = ready & start & (row == 0)
        prime: uint1_t = bootstrap & (~old_fault) & (~composing) & (~priming) & (~prepared)
        requested: uint1_t = ready & start & (row != 0) & (row == prepared_row)
        dispatch: uint1_t = prepared & (priming | requested) & (~composing) & (~old_fault)
        build_next: uint1_t = dispatch & (prepared_row < HEIGHT-1)
        target: uint11_t = 0
        source_count: uint10_t = 0
        if dispatch:
            current_row = prepared_row
            current_count = prepared_count
            target = prepared_row + 1
            source_count = prepared_count

        read: Feedback[uint1_t]
        address: Feedback[uint9_t]
        assets = read_assets(row)
        status = banks(prime | build_next, target, source_count, read, address, owner, assets)
        verified: uint1_t = report_check(status.curve_ready, status.curve_error)
        # The capture scene is immutable. A row and its outstanding reads
        # retire normally before a following dispatch can reuse its bank.
        text_upload = y_upload_t(enable=upload.enable | assets.text_write, kind=upload.kind | assets.text_write,
            index=uint9_t(assets.index), data=assets.data)
        result = compose(current_row, current_count, text_upload, config, 1,
                         text, font_a, font_b, dispatch, 0, take, 0, 0, status.response)
        read = result.read
        address = result.address

        if prime:
            priming = 1
        if dispatch:
            priming = 0
            prepared = 0
            composing = 1
            owner = current_row
            owner_count = current_count
        elif result.pixels.done:
            composing = 0
        if status.done:
            prepared = 1
            prepared_row = status.row
            prepared_count = status.count
        schedule_error: uint1_t = (upload.enable & uint1_t(reject_upload)) | (ready & start & (~(prime | dispatch)))
        kind: uint4_t = first_kind
        if not old_fault:
            if status.fault:
                kind = 2
            elif result.pixels.error:
                kind = result.pixels.fault_kind
            elif schedule_error:
                kind = 5
        if status.fault | result.pixels.error | schedule_error:
            fault = 1
            first_kind = kind
        pixels: x_pixels_t = result.pixels
        pixels.error = result.pixels.error | status.fault | old_fault | (ready & (~verified))
        pixels.fault_kind = kind
        return pixels
    return produce
