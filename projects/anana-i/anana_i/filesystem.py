# pyright: reportInvalidTypeForm=none
"""Sealed, bounded MFS1 service behind the actual principal-authority fabric.

Only the trusted composition may see the private block lane or verification
port. The volume is immutable for the entire fenced domain.
"""
from pypeline import *
from ram import make_ram
from anana_i.channels import request_t, payload_t, response_t, uint128_t, uint256_t
from anana_i.crossbar import dispatch_t, service_response_t, service_payload_t, attestation_t
from anana_i.authority import catalog_t, guard_t, name_valid
from anana_i.authority_fabric import make_secured_crossbar, filesystem_guard_t
from anana_i.journal import make_journal, query_t, uint512_t
from anana_i.error_codes import FILESYSTEM_INVALID_HEADER, FILESYSTEM_READ_FAILED, DEADLINE

BOOT, MOUNT, IDLE, START, QUERY, READ_REQ, READ_WAIT, COMMIT, FETCH, LOAD, STREAM, TERMINAL, FAILED = range(13)


@struct
class block_request_t(NamedTuple):
    valid: uint1_t
    address: uint24_t
    length: uint7_t


@struct
class block_return_t(NamedTuple):
    ready: uint1_t
    valid: uint1_t
    error: uint1_t
    data: uint512_t
    boot_ready: uint1_t
    boot_fault: uint16_t


@struct
class verify_t(NamedTuple):
    valid: uint1_t
    name: uint256_t
    length: uint8_t


@struct
class endpoint_t(NamedTuple):
    ready: uint1_t
    mounted: uint1_t
    fault: uint16_t
    block: block_request_t
    guard: filesystem_guard_t
    payload_valid: uint1_t
    payload: service_payload_t
    response_valid: uint1_t
    response: service_response_t
    verify_ready: uint1_t
    verify_done: uint1_t
    verify_status: uint8_t
    catalog: catalog_t


def make_filesystem():
    journal = make_journal()
    # Full 8191-byte reservation, physically 128 x 64 bytes. One extra byte
    # is unused; a partial final block is zero padded by the private flash lane.
    stage, _ = make_ram(uint512_t, 128, ports=('w', 'r'), read_latency=1)

    @pipeline_latency(0)
    def endpoint(reset: uint1_t, domain: uint64_t, dispatched: uint1_t, dispatched_record: dispatch_t,
                 cancel: uint1_t, commit_ready: uint1_t, decision: uint8_t,
                 payload_ready: uint1_t, response_ready: uint1_t,
                 flash: block_return_t, verify: verify_t) -> endpoint_t:
        phase: Reg[uint4_t] = BOOT
        p: uint4_t = phase
        saved: Reg[dispatch_t]
        private: Reg[uint1_t] = 0
        q: Reg[query_t]
        pending_cancel: Reg[uint1_t] = 0
        boot_fault: Reg[uint16_t] = 0
        mounted: Reg[uint1_t] = 0
        published: Reg[block_request_t]
        selected: Reg[uint128_t] = 0
        status: Reg[uint8_t] = 0
        size: Reg[uint14_t] = 0
        blocks: Reg[uint8_t] = 0
        sent: Reg[uint14_t] = 0
        cursor: Reg[uint24_t] = 0
        chunk: Reg[uint7_t] = 0
        shift: Reg[uint512_t] = 0
        catalog: Reg[catalog_t]
        age: Reg[uint64_t] = 0
        cache_done: uint1_t = 0
        cache_status: uint8_t = 0
        write: uint1_t = 0
        data: uint512_t = 0
        write_index: uint7_t = uint7_t(blocks)
        read_index: uint7_t = uint7_t(sent >> 6)
        accepted_flash: uint1_t = published.valid & flash.ready & (~reset)
        mount: uint1_t = (p == BOOT) & flash.boot_ready & (flash.boot_fault == 0)
        read_lane: uint1_t = (p == READ_REQ) | (p == READ_WAIT)
        j = journal(reset, mount, p == START, q, pending_cancel | cancel,
                    accepted_flash & (~read_lane), flash.valid & (~read_lane), flash.error,
                    flash.data, p == QUERY, p == QUERY)
        if p == BOOT:
            if flash.boot_fault != 0:
                boot_fault = flash.boot_fault
                phase = FAILED
            elif mount:
                phase = MOUNT
                age = 0
        elif p == MOUNT:
            age = age + 1
            if j.mount_status != 0:
                boot_fault = FILESYSTEM_INVALID_HEADER if j.mount_status == 12 else FILESYSTEM_READ_FAILED
                phase = FAILED
            elif j.mounted:
                mounted = 1
                phase = IDLE
            elif age >= 4000000:
                boot_fault = DEADLINE
                phase = FAILED
        elif p == IDLE:
            if dispatched:
                saved = dispatched_record
                private = 0
                q = query_t(operation=uint8_t(2) if (dispatched_record.request.opcode == 1) & (dispatched_record.request.selector == 2) else dispatched_record.request.opcode,
                    name=dispatched_record.request.name, name_length=dispatched_record.request.name_length, digest=dispatched_record.request.object,
                    offset=dispatched_record.request.offset, count=dispatched_record.request.length)
                phase = START
            elif verify.valid:
                check: request_t
                check.name = verify.name
                check.name_length = verify.length
                if name_valid(check):
                    private = 1
                    q = query_t(operation=1, name=verify.name, name_length=verify.length, digest=0, offset=0, count=0)
                    phase = START
                else:
                    cache_done = 1
                    cache_status = 1
            if phase == START:
                selected = 0
                status = 0
                size = 0
                sent = 0
                blocks = 0
                pending_cancel = 0
                age = 0
        elif p == START:
            if j.query_ready:
                phase = QUERY
        elif p == QUERY:
            if j.row_valid:
                write = 1
                data = j.row
                blocks = blocks + 1
            if j.done:
                status = j.status
                selected = j.digest
                if private:
                    # Only an independently verified current binding may select
                    # a new snapshot. No caller-supplied digest enters this cache.
                    clean: catalog_t
                    catalog = clean
                    if j.status == 0:
                        catalog = catalog_t(valid=1, domain=domain, name=q.name, current=j.digest)
                    cache_done = 1
                    cache_status = j.status
                    phase = IDLE
                elif status != 0:
                    phase = COMMIT
                elif saved.request.opcode == 1:
                    end: uint64_t = uint64_t(saved.request.offset) + uint64_t(saved.request.length)
                    if end > uint64_t(j.size):
                        status = 9
                        phase = COMMIT
                    else:
                        size = uint14_t(saved.request.length)
                        cursor = j.address + uint24_t(saved.request.offset)
                        chunk = uint7_t(size) if size < 64 else uint7_t(64)
                        phase = COMMIT if size == 0 else READ_REQ
                elif saved.request.opcode == 2:
                    size = 20
                    data = uint512_t(j.digest) | (uint512_t(j.size) << 128)
                    write = 1
                    blocks = 1
                    phase = COMMIT
                else:
                    size = uint14_t(j.rows) << 6
                    phase = COMMIT
        elif p == READ_REQ:
            if accepted_flash:
                phase = READ_WAIT
            # Once offered, the private command must drain even if cancelled.
        elif p == READ_WAIT:
            if flash.valid:
                if flash.error:
                    status = 10
                    phase = COMMIT
                elif pending_cancel | cancel:
                    status = 13
                    phase = COMMIT
                else:
                    write = 1
                    data = flash.data
                    blocks = blocks + 1
                    cursor = cursor + uint24_t(chunk)
                    staged: uint14_t = uint14_t(blocks) << 6
                    if staged >= size:
                        phase = COMMIT
                    else:
                        remaining: uint14_t = size - staged
                        chunk = uint7_t(remaining) if remaining < 64 else uint7_t(64)
                        phase = READ_REQ
        elif p == COMMIT:
            if commit_ready:
                # The fabric, not this service, emits all denied/error terminals.
                if decision == 0:
                    phase = TERMINAL if size == 0 else FETCH
                else:
                    phase = IDLE
        elif p == LOAD:
            # Synchronous one-clock RAM read, below.
            phase = STREAM
        elif p == STREAM:
            if payload_ready:
                shift = shift >> 8
                sent = sent + 1
                if sent == size:
                    phase = TERMINAL
                elif uint6_t(sent) == 0:
                    phase = FETCH
        elif p == TERMINAL:
            if response_ready:
                phase = IDLE
        if (p == START) | (p == QUERY) | (p == READ_REQ) | (p == READ_WAIT):
            if not private:
                pending_cancel = pending_cancel | cancel
            else:
                age = age + 1
                if age >= 160000000000:
                    boot_fault = DEADLINE
                    phase = FAILED
        ram = stage(stage.p0_in_t(addr=write_index, wr_data=data, wr_en=write & (~reset), valid=1),
                    stage.p1_in_t(addr=read_index, valid=(p == FETCH) & (~reset)))
        if p == FETCH:
            phase = LOAD
        elif p == LOAD:
            shift = ram.p1.rd_data
        # An unexpected private-lane failure stops new disclosure, retaining any
        # unresolved command/reservation until a fenced reset. Already committed
        # output may finish from staging (never from a restarted flash read).
        if (flash.boot_fault != 0) & (boot_fault == 0):
            boot_fault = flash.boot_fault
        # Next registered offer. The fabric sees this exact record on the next
        # edge; this FSM consumes only handshakes for its previous offer.
        out: endpoint_t
        if not reset:
            if phase == READ_REQ:
                out.block = block_request_t(valid=1, address=cursor, length=chunk)
            elif (phase != FAILED) & (~read_lane) & j.flash_valid & (~accepted_flash):
                out.block = block_request_t(valid=1, address=j.flash_address, length=j.flash_length)
            elif (phase == FAILED) & published.valid & (~accepted_flash):
                # A watchdog is not a fence: hold an already offered block
                # command until acceptance or coordinated reset, never replace it.
                out.block = published
            if (phase == COMMIT) & (boot_fault == 0):
                out.guard.evidence = guard_t(commit=1, ticket=saved.ticket, domain=saved.request.domain,
                    transaction=saved.request.transaction, selected=selected, public_result=status == 0, inspection_admin=0,
                    catalog=catalog_t(valid=status == 0, domain=saved.request.domain,
                                      name=saved.request.name, current=selected))
                out.guard.status = status
            if phase == STREAM:
                out.payload_valid = 1
                out.payload = service_payload_t(ticket=saved.ticket, domain=saved.request.domain,
                    payload=payload_t(transaction=saved.request.transaction, data=uint8_t(shift), last=uint8_t(sent+1 == size)))
            if phase == TERMINAL:
                out.response_valid = 1
                out.response = service_response_t(ticket=saved.ticket, response=response_t(version=2,
                    transaction=saved.request.transaction, domain=saved.request.domain, length=uint16_t(size),
                    status=0, reserved=0, epoch=0, reserved_tail=0))
            out.ready = (phase == IDLE) & (boot_fault == 0)
            out.verify_ready = out.ready
            out.verify_done = cache_done
            out.verify_status = cache_status
            out.mounted = mounted
            out.fault = boot_fault
            out.catalog = catalog
        else:
            phase = BOOT
            mounted = 0
            boot_fault = 0
            pending_cancel = 0
            clean_catalog: catalog_t
            catalog = clean_catalog
        published = out.block
        return out
    return endpoint


def make_filesystem_fabric(topology, lifecycle_sources=(), inspection_budget=4000000):
    """No external service/guard inputs: the only FS producer is the verified endpoint.

    verify is a protected provisioning port, not a public opcode. It verifies
    one current Name in the immutable volume before a root/admin snapshot INSTALL.
    A subsequent verify may replace the one-entry certificate, never a grant.
    """
    router, fabric_t = make_secured_crossbar(topology, lifecycle_sources, True, inspection_budget, filesystem=True)
    fs = make_filesystem()
    n, m = len(topology.ports), len(topology.budgets)
    fs_lane = next(r.service for r in topology.routes if r.path == (2,))
    broker_lane = next(r.service for r in topology.routes if r.path == (5,))
    if fs_lane < 0 or broker_lane < 0:
        raise ValueError("filesystem and broker routes require private service lanes")

    @struct
    class result_t(NamedTuple):
        request_ready: uint1_t[n]
        cancel_ready: uint1_t[n]
        response_valid: uint1_t[n]
        response: response_t[n]
        payload_valid: uint1_t[n]
        payload: payload_t[n]
        mounted: uint1_t
        fault: uint16_t
        idle: uint1_t
        verify_ready: uint1_t
        verify_done: uint1_t
        verify_status: uint8_t
        block: block_request_t

    @pipeline_latency(0)
    def composition(requests: request_t[n], valid: uint1_t[n], attest: attestation_t[n],
                    controls: request_t[n], control_valid: uint1_t[n], response_ready: uint1_t[n],
                    payload_ready: uint1_t[n], domain: uint64_t, reset: uint1_t,
                    flash: block_return_t, verify: verify_t, inspection_admin: uint1_t) -> result_t:
        previous: Reg[endpoint_t]
        boot_domain: Reg[uint64_t] = 0
        first_fault: Reg[uint16_t] = 0
        admissible: uint1_t[m]
        service_ready: uint1_t[m]
        response_valid: uint1_t[m]
        responses: service_response_t[m]
        payload_valid: uint1_t[m]
        payloads: service_payload_t[m]
        guards: filesystem_guard_t[m]
        for i in range(m):
            admissible[i] = 1
        admissible[fs_lane] = previous.ready & (~verify.valid)
        service_ready[fs_lane] = previous.ready
        responses[fs_lane] = previous.response
        response_valid[fs_lane] = previous.response_valid
        payloads[fs_lane] = previous.payload
        payload_valid[fs_lane] = previous.payload_valid
        guards[fs_lane] = previous.guard
        if flash.boot_fault != 0:
            guards[fs_lane].evidence.commit = 0
        guards[broker_lane].evidence.catalog = previous.catalog
        guards[broker_lane].evidence.inspection_admin = inspection_admin
        # Gate all new ingress on boot success. The fabric still runs/drains
        # admitted traffic after a fault and owns all ordinary reply identities.
        enabled: uint1_t[n]
        for i in range(n):
            enabled[i] = valid[i] & previous.mounted & (previous.fault == 0) & (first_fault == 0)
        routed = router(requests, enabled, attest, controls, control_valid, response_ready, payload_ready,
                         admissible, service_ready, responses, response_valid, payloads, payload_valid,
                         domain, reset, guards)
        trusted = verify_t(valid=verify.valid & routed.idle & previous.ready & (routed.fault == 0),
                           name=verify.name, length=verify.length)
        if reset:
            boot_domain = domain
        next_fs = fs(reset, boot_domain, routed.service_valid[fs_lane] & previous.ready,
                     routed.service[fs_lane], routed.service_cancel[fs_lane],
                     routed.commit_ready[fs_lane] & guards[fs_lane].evidence.commit, routed.commit_status[fs_lane],
                     routed.service_payload_ready[fs_lane] & previous.payload_valid,
                     routed.service_response_ready[fs_lane] & previous.response_valid,
                     flash, trusted)
        verification_ready: uint1_t = routed.idle & previous.verify_ready & (routed.fault == 0)
        if reset:
            first_fault = 0
        elif first_fault == 0:
            first_fault = routed.fault if routed.fault != 0 else next_fs.fault
        previous = next_fs
        return result_t(request_ready=routed.request_ready, cancel_ready=routed.cancel_ready,
            response_valid=routed.response_valid, response=routed.response, payload_valid=routed.payload_valid,
            payload=routed.payload, mounted=next_fs.mounted,
            fault=first_fault,
            idle=routed.idle & next_fs.ready, verify_ready=verification_ready,
            verify_done=next_fs.verify_done, verify_status=next_fs.verify_status, block=next_fs.block)
    return composition, result_t
