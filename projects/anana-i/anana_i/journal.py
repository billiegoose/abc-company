# pyright: reportInvalidTypeForm=none
"""Private immutable MFS1 query engine, one clock, no public authority surface.

The trusted flash lane packs 1..64 bytes into one zero-padded little-endian
block. Only one read may be outstanding. See JOURNAL.md for bounds and adapter
obligations. Legacy fixed-name consumers are unchanged.
"""
from pypeline import *
from anana_i.channels import uint128_t, uint256_t
from anana_i.journal_record import (INDEX, SLOTS, uint512_t, protected_name,
    padded_name, overlap, validation_t, validate_byte, valid_record)
from anana_i.blake2s import INITIAL, compression_t, make_compressor
from anana_i.journal_storage import make_index

# Private operations: 1 resolves current binding, not a wire READ; 2..4 match ABI.
CURRENT, OPEN_HASH, LIST, HISTORY = 1, 2, 3, 4
OK, UNSUPPORTED, DENIED, NOT_FOUND, RANGE, CORRUPT, HASH_CONFLICT, INVALID_HEADER = 0, 2, 3, 8, 9, 10, 11, 12
CANCELLED = 13
IDLE, FLASH_REQ, FLASH_WAIT, VALIDATE, CHECK, NEXT_INDEX, OUTER_ISSUE, OUTER_EVAL, INNER, READY, SCAN_ISSUE, SCAN_EVAL, SCAN_END, ROW, DONE, ALIAS_START, HASH_START, HASH_ROUND, FAILED, HASH_INIT, HASH_FINISH = range(21)
INDEX_READ, ALIAS_A, ALIAS_B, HASH_READ = range(4)
HEADER_FIRST = int.from_bytes(b'MFS1\x01\x40' + b'\xff'*58, 'little')
ERASED = (1 << 512) - 1


@struct
class query_t(NamedTuple):
    operation: uint8_t
    name: uint256_t  # ABI zero-padded UTF-8, validated by trusted caller
    name_length: uint8_t
    digest: uint128_t
    offset: uint32_t
    count: uint16_t


@struct
class journal_t(NamedTuple):
    mounted: uint1_t
    mount_status: uint8_t
    query_ready: uint1_t
    flash_valid: uint1_t
    flash_address: uint24_t
    flash_length: uint7_t
    row_valid: uint1_t
    row: uint512_t
    done: uint1_t
    status: uint8_t
    rows: uint7_t
    digest: uint128_t
    address: uint24_t  # private verified extent, never a wire result
    size: uint24_t


@struct
class hash_command_t(NamedTuple):
    reset: uint1_t
    start: uint1_t
    block: uint512_t
    chaining: uint256_t
    count: uint32_t
    final: uint1_t


@struct
class control_t(NamedTuple):
    result: journal_t
    command: hash_command_t


def make_journal_control():
    # Compact committed rows, in slot order. All 1020 physical slots are read.
    index = make_index()

    # Explicitly self-timed FSM: the synchronous RAM outputs are consumed
    # on their physical next clock, never by automatic pipeline alignment.
    @pipeline_latency(0)
    def journal(reset: uint1_t, mount: uint1_t, query_valid: uint1_t, query: query_t, cancel: uint1_t,
                flash_ready: uint1_t, block_valid: uint1_t, block_error: uint1_t,
                block_data: uint512_t, row_ready: uint1_t, done_ready: uint1_t, compressed: compression_t) -> control_t:
        phase: Reg[uint5_t] = IDLE
        p: uint5_t = phase
        mounted: Reg[uint1_t] = 0
        was_mounted: uint1_t = mounted
        mount_status: Reg[uint8_t] = 0
        flash_kind: Reg[uint2_t] = 0
        flash_address: Reg[uint24_t] = 0
        flash_length: Reg[uint7_t] = 0
        index_block: Reg[uint11_t] = 0
        used: Reg[uint11_t] = 0
        has_protected: Reg[uint1_t] = 0
        # Mount record, alias comparison and hash message have disjoint lifetimes.
        scratch: Reg[uint512_t] = 0
        shift: Reg[uint512_t] = 0
        pos: Reg[uint6_t] = 0
        validation: Reg[validation_t]
        write_raw: Reg[uint1_t] = 0
        write_addr: Reg[uint10_t] = 0
        write_direct: Reg[uint1_t] = 0
        write_hidden: Reg[uint1_t] = 0
        flag_addr: Reg[uint10_t] = 0
        flag_value: Reg[uint1_t] = 0
        outer: Reg[uint11_t] = 0
        outer_row: Reg[uint512_t] = 0
        second_pass: Reg[uint1_t] = 0
        comparisons: Reg[uint20_t] = 0
        flagged: Reg[uint1_t] = 0
        cursor: Reg[uint11_t] = 0
        operation: Reg[uint8_t] = 0
        scan_mode: Reg[uint8_t] = 0
        name: Reg[uint256_t] = 0
        name_len: Reg[uint8_t] = 0
        digest: Reg[uint128_t] = 0
        offset: Reg[uint32_t] = 0
        limit: Reg[uint16_t] = 0
        matched: Reg[uint11_t] = 0
        emitted: Reg[uint7_t] = 0
        # Latest selection and stalled row share the same immutable owner.
        latest_found: Reg[uint1_t] = 0
        latest_hidden: Reg[uint1_t] = 0
        candidate: Reg[uint1_t] = 0
        scoped: Reg[uint1_t] = 0
        denied: Reg[uint1_t] = 0
        conflict: Reg[uint1_t] = 0
        address: Reg[uint24_t] = 0
        size: Reg[uint24_t] = 0
        alias_address: Reg[uint24_t] = 0
        blob_pos: Reg[uint24_t] = 0
        h: Reg[uint256_t] = 0
        hash_final: Reg[uint1_t] = 0
        row: Reg[uint512_t] = 0
        row_resume: Reg[uint5_t] = READY
        status: Reg[uint8_t] = 0
        cancel_pending: Reg[uint1_t] = 0
        saved_emitted: uint7_t = emitted

        # Registered RAM reads: inner comparisons consume one tagged row/clock.
        rd: uint1_t = ((p == OUTER_ISSUE) | (p == SCAN_ISSUE) | (p == INNER)) & (~reset)
        rd_index: uint11_t = outer if p == OUTER_ISSUE else cursor
        rd = rd & (rd_index < used)
        a = index(reset, write_raw, write_addr, scratch, write_direct, write_hidden,
                  flag_addr, flag_value, rd, uint10_t(rd_index))
        r: uint512_t = a.row
        hidden_row: uint1_t = has_protected & a.hidden
        rname: uint256_t = r[439:184]
        rdigest: uint128_t = r[135:8]
        rstatus: uint8_t = r[503:496]
        retained: uint1_t = (rstatus == 255) | (rstatus == 253)
        result = journal_t(mounted=mounted, mount_status=mount_status, query_ready=p == READY,
            flash_valid=p == FLASH_REQ, flash_address=flash_address if p == FLASH_REQ else uint24_t(0),
            flash_length=flash_length if p == FLASH_REQ else uint7_t(0), row_valid=p == ROW,
            row=row if p == ROW else uint512_t(0), done=p == DONE,
            status=status if p == DONE else uint8_t(0), rows=emitted if p == DONE else uint7_t(0),
            digest=digest if (p == DONE) & (status == OK) & (operation <= 2) else uint128_t(0),
            address=address if (p == DONE) & (status == OK) & (operation <= 2) else uint24_t(0),
            size=size if (p == DONE) & (status == OK) & (operation <= 2) else uint24_t(0))
        command = hash_command_t(reset=reset | ((p != HASH_INIT) & (p != HASH_ROUND)),
            start=p == HASH_INIT, block=scratch, chaining=h, count=uint32_t(blob_pos), final=hash_final)
        write_raw = 0
        write_direct = 0
        write_hidden = 0

        if p == IDLE:
            if mount:
                phase = FLASH_REQ
                flash_kind = INDEX_READ
                flash_address = INDEX
                flash_length = 64
                index_block = 0
        elif p == FLASH_REQ:
            if flash_ready:
                phase = FLASH_WAIT
        elif p == FLASH_WAIT:
            if block_valid:
                if block_error:
                    if flash_kind == INDEX_READ:
                        mount_status = CORRUPT
                        phase = FAILED
                    else:
                        status = CORRUPT
                        phase = DONE
                elif flash_kind == INDEX_READ:
                    if index_block < 4:
                        expected: uint512_t = uint512_t(HEADER_FIRST) if index_block == 0 else uint512_t(ERASED)
                        if block_data != expected:
                            mount_status = INVALID_HEADER
                            phase = FAILED
                        else:
                            phase = NEXT_INDEX
                    elif block_data[511:504] != 0:
                        phase = NEXT_INDEX  # ignore all uncommitted/torn rows
                    else:
                        scratch = block_data
                        shift = block_data
                        pos = 0
                        validation = validation_t(crc=0xffffffff, good=1, left=0, low=128, high=191)
                        phase = VALIDATE
                elif flash_kind == ALIAS_A:
                    scratch = block_data
                    flash_address = alias_address + blob_pos
                    flash_kind = ALIAS_B
                    phase = FLASH_REQ
                elif flash_kind == ALIAS_B:
                    if block_data != scratch:
                        status = HASH_CONFLICT
                        phase = DONE
                    else:
                        blob_pos = blob_pos + uint24_t(flash_length)
                        if blob_pos == size:
                            cursor = cursor + 1
                            phase = SCAN_ISSUE
                        else:
                            phase = ALIAS_START
                else:
                    scratch = block_data
                    blob_pos = blob_pos + uint24_t(flash_length)
                    hash_final = blob_pos == size
                    phase = HASH_INIT
        elif p == VALIDATE:
            validation = validate_byte(validation, uint8_t(shift), pos, scratch[447:440])
            shift = shift >> 8
            if pos == 57:
                phase = CHECK
            else:
                pos = pos + 1
        elif p == CHECK:
            if not valid_record(scratch, validation):
                mount_status = CORRUPT
                phase = FAILED
            else:
                write_raw = 1
                write_addr = uint10_t(used)
                used = used + 1
                # Initialize classification for each newly compacted row; stale
                # RAM from a fenced earlier volume cannot influence this mount.
                flag_addr = uint10_t(used - 1)
                flag_value = protected_name(scratch[439:184])
                write_direct = 1
                has_protected = has_protected | flag_value
                phase = NEXT_INDEX
        elif p == NEXT_INDEX:
            if index_block == 1023:
                if has_protected:
                    outer = 0
                    second_pass = 0
                    phase = OUTER_ISSUE
                else:
                    mounted = 1
                    phase = READY
            else:
                index_block = index_block + 1
                flash_address = uint24_t(INDEX) + (uint24_t(index_block) << 6)
                phase = FLASH_REQ
        elif p == OUTER_ISSUE:
            phase = OUTER_EVAL
        elif p == OUTER_EVAL:
            outer_row = r
            flagged = 0
            cursor = 0
            # Pass one scans only protected-name outer rows, marking every
            # intersecting inner row. Pass two scans only not-directly-marked
            # outer rows, propagating direct digests without extent transitivity.
            scan: uint1_t = protected_name(rname) if not second_pass else ~a.direct
            if scan:
                phase = INNER
            else:
                if second_pass:
                    flag_addr = uint10_t(outer)
                    flag_value = 1
                    write_hidden = 1
                outer = outer + 1
                if outer == used:
                    if second_pass:
                        mounted = 1
                        phase = READY
                    else:
                        second_pass = 1
                        outer = 0
                        phase = OUTER_ISSUE
                else:
                    phase = OUTER_ISSUE
        elif p == INNER:
            if rd:
                cursor = cursor + 1
            if a.valid:
                comparisons = comparisons + 1
                if second_pass:
                    flagged = flagged | (a.direct & (rdigest == outer_row[135:8]))
                elif overlap(r, outer_row):
                    # Direct RAM was initialized to protected-name membership.
                    # Only set bits here (including multiple intersecting rows).
                    flag_addr = a.addr
                    flag_value = 1
                    write_direct = 1
                if a.addr == used - 1:
                    if second_pass:
                        flag_addr = uint10_t(outer)
                        flag_value = flagged
                        write_hidden = 1
                    outer = outer + 1
                    if outer == used:
                        if second_pass:
                            mounted = 1
                            phase = READY
                        else:
                            second_pass = 1
                            outer = 0
                            phase = OUTER_ISSUE
                    else:
                        phase = OUTER_ISSUE
        elif p == READY:
            if query_valid:
                cancel_pending = 0
                operation = query.operation
                scan_mode = query.operation
                name = padded_name(query.name, query.name_length)
                name_len = query.name_length
                digest = query.digest
                offset = query.offset
                limit = query.count
                cursor = 0
                matched = 0
                emitted = 0
                latest_found = 0
                latest_hidden = 0
                candidate = 0
                scoped = 0
                denied = 0
                conflict = 0
                address = 0
                size = 0
                status = OK
                phase = SCAN_ISSUE
                if protected_name(name):
                    status = DENIED
                    phase = DONE
                elif (operation < 1) | (operation > 4):
                    status = UNSUPPORTED
                    phase = DONE
                elif (operation >= 3) & (limit > 100):
                    status = RANGE
                    phase = DONE
        elif p == SCAN_ISSUE:
            if cursor == used:
                phase = SCAN_END
            else:
                phase = SCAN_EVAL
        elif p == SCAN_EVAL:
            phase = SCAN_ISSUE
            cursor = cursor + 1
            if (scan_mode == LIST) | (scan_mode == CURRENT):
                if (rname == name) & (name_len != 0):
                    row = r
                    latest_found = 1
                    latest_hidden = hidden_row
            elif scan_mode == HISTORY:
                if (rname == name) & (~hidden_row):
                    if (uint32_t(matched) >= offset) & (uint16_t(emitted) < limit):
                        row = r
                        emitted = emitted + 1
                        row_resume = SCAN_ISSUE
                        phase = ROW
                    matched = matched + 1
            elif scan_mode == OPEN_HASH:
                if rdigest == digest:
                    denied = denied | hidden_row
                    if retained:
                        scoped = scoped | (rname == name)
                        if not candidate:
                            address = r[159:136]
                            size = r[183:160]
                            candidate = 1
                        else:
                            conflict = conflict | (size != r[183:160])
            elif (rdigest == digest) & retained & (r[159:136] != address) & (size != 0):
                # Second scan compares every distinct-address retained reference.
                cursor = cursor - 1
                alias_address = r[159:136]
                blob_pos = 0
                phase = ALIAS_START
        elif p == SCAN_END:
            phase = DONE
            if scan_mode == HISTORY:
                if offset > uint32_t(matched):
                    status = RANGE
            elif (scan_mode == LIST) | (scan_mode == CURRENT):
                present: uint1_t = latest_found & (row[503:496] == 255)
                if scan_mode == LIST:
                    visible: uint1_t = present & (~latest_hidden)
                    if offset > uint32_t(visible):
                        status = RANGE
                    elif visible & (offset == 0) & (limit != 0):
                        emitted = 1
                        row_resume = DONE
                        phase = ROW
                elif ~present:
                    status = NOT_FOUND
                elif latest_hidden:
                    status = DENIED
                else:
                    digest = row[135:8]
                    cursor = 0
                    scan_mode = OPEN_HASH
                    phase = SCAN_ISSUE
            elif scan_mode == OPEN_HASH:
                if denied:
                    status = DENIED
                elif digest == 0:
                    status = UNSUPPORTED
                elif ~scoped:
                    status = NOT_FOUND
                elif conflict:
                    status = HASH_CONFLICT
                else:
                    cursor = 0
                    scan_mode = 5
                    phase = SCAN_ISSUE
            else:
                blob_pos = 0
                h = uint256_t(INITIAL)
                phase = HASH_START
        elif p == ROW:
            if row_ready:
                phase = row_resume
        elif p == ALIAS_START:
            remaining: uint24_t = size - blob_pos
            flash_length = uint7_t(remaining) if remaining < 64 else uint7_t(64)
            flash_address = address + blob_pos
            flash_kind = ALIAS_A
            phase = FLASH_REQ
        elif p == HASH_START:
            if size == 0:
                scratch = 0
                hash_final = 1
                phase = HASH_INIT
            else:
                remaining: uint24_t = size - blob_pos
                flash_length = uint7_t(remaining) if remaining < 64 else uint7_t(64)
                flash_address = address + blob_pos
                flash_kind = HASH_READ
                phase = FLASH_REQ
        elif p == HASH_INIT:
            phase = HASH_ROUND
        elif p == HASH_ROUND:
            if compressed.done:
                h = compressed.chaining
                phase = HASH_FINISH
        elif p == HASH_FINISH:
            if hash_final:
                if uint128_t(h) != digest:
                    status = CORRUPT
                phase = DONE
            else:
                phase = HASH_START
        elif p == DONE:
            if done_ready:
                phase = READY
        # Private precommit cancellation waits for any already offered flash
        # command/block or metadata row to drain. A terminal is irrevocable.
        if was_mounted & (p != READY) & (p != DONE):
            cancel_pending = cancel_pending | cancel
            if cancel_pending:
                safe: uint1_t = (p != FLASH_REQ) & ((p != FLASH_WAIT) | block_valid) & ((p != ROW) | row_ready)
                if safe:
                    emitted = saved_emitted
                    phase = DONE
                    status = CANCELLED
        if comparisons > SLOTS * SLOTS:
            # An impossible schedule violation fails closed, even at the final
            # classification edge; no partially classified index is published.
            phase = FAILED
            mounted = 0
            mount_status = CORRUPT
        if reset:  # caller has fenced flash and all private result consumers
            phase = IDLE
            mounted = 0
            mount_status = 0
            used = 0
            has_protected = 0
            comparisons = 0
            cancel_pending = 0
            write_raw = 0
            write_direct = 0
            write_hidden = 0
        return control_t(result=result, command=command)

    return journal


def make_journal():
    control = make_journal_control()
    compress = make_compressor()

    @pipeline_latency(0)
    def journal(reset: uint1_t, mount: uint1_t, query_valid: uint1_t, query: query_t, cancel: uint1_t,
                flash_ready: uint1_t, block_valid: uint1_t, block_error: uint1_t,
                block_data: uint512_t, row_ready: uint1_t, done_ready: uint1_t) -> journal_t:
        # Register the return boundary so digest comparison cannot extend the
        # compression arithmetic path. The command owns the immutable inputs.
        feedback: Reg[compression_t]
        out = control(reset, mount, query_valid, query, cancel, flash_ready, block_valid,
                      block_error, block_data, row_ready, done_ready, feedback)
        cmd = out.command
        feedback = compress(cmd.reset, cmd.start, cmd.block, cmd.chaining, cmd.count, cmd.final)
        return out.result

    return journal
