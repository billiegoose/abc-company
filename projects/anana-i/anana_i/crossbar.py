# pyright: reportInvalidTypeForm=none
"""Sparse single-clock ABI v2 fabric. All signals describe the pre-edge state.

Private service envelopes and attestation wires are trusted hardware sidebands,
not wire-frame fields. See ROUTING.md for admission, reset and progress contracts.
"""
from pypeline import *
from anana_i.channels import request_t, response_t, payload_t
from anana_i.topology import address
from anana_i.error_codes import CHANNEL_STALL, DEADLINE, MALFORMED_FRAME


@struct
class attestation_t(NamedTuple):
    source: uint64_t
    endpoint: uint32_t
    domain: uint64_t


@struct
class dispatch_t(NamedTuple):
    request: request_t
    source: uint64_t
    application: uint32_t
    incarnation: uint32_t
    ticket: uint32_t


@struct
class service_response_t(NamedTuple):
    response: response_t
    ticket: uint32_t


@struct
class service_payload_t(NamedTuple):
    payload: payload_t
    ticket: uint32_t
    domain: uint64_t


@hw_func
def canonical(path: uint64_t) -> uint1_t:
    depth: uint8_t = uint8_t(path)
    good: uint1_t = (depth >= 1) & (depth <= 4) & ((path >> 40) == 0)
    for k in range(4):
        component: uint8_t = uint8_t(path >> (8 * (k + 1)))
        good = good & ((component != 0) if depth > k else (component == 0))
    return good


def make_crossbar(topology, secured=False, lifecycle_sources=(), inspection=True, inspection_budget=4000000):
    if secured:
        from anana_i.authority_fabric import make_secured_crossbar
        return make_secured_crossbar(topology, lifecycle_sources, inspection, inspection_budget)
    topology.validate()
    n, m = len(topology.ports), len(topology.budgets)
    route_paths = tuple(address(r.path) for r in topology.routes)
    route_inc = tuple(r.incarnation for r in topology.routes)
    route_services = tuple(r.service + 1 for r in topology.routes)
    source_paths = tuple(address(s.path) for s in topology.sources)
    source_endpoints = tuple(s.endpoint for s in topology.sources)
    applications = tuple(s.application for s in topology.sources)
    incarnations = tuple(s.incarnation for s in topology.sources)
    permissions = tuple(sum(int(topology.permits(i, b)) << i for i in range(n))
                        for b in range(len(topology.sources)))
    budgets = topology.budgets
    nr, ns = len(route_paths), len(source_paths)

    @struct
    class fabric_t(NamedTuple):
        request_ready: uint1_t[n]
        cancel_ready: uint1_t[n]
        response_valid: uint1_t[n]
        response: response_t[n]
        payload_valid: uint1_t[n]
        payload: payload_t[n]
        service_valid: uint1_t[m]
        service: dispatch_t[m]
        service_cancel: uint1_t[m]
        service_response_ready: uint1_t[m]
        service_payload_ready: uint1_t[m]
        fault: uint16_t
        idle: uint1_t

    @hw_func
    def crossbar(requests: request_t[n], valid: uint1_t[n],
                 attest: attestation_t[n], controls: request_t[n], control_valid: uint1_t[n],
                 response_ready: uint1_t[n], payload_ready: uint1_t[n],
                 admissible: uint1_t[m], service_ready: uint1_t[m],
                 responses: service_response_t[m], response_valid: uint1_t[m],
                 payloads: service_payload_t[m], payload_valid: uint1_t[m],
                 new_domain: uint64_t, fenced_reset: uint1_t) -> fabric_t:
        domain: Reg[uint64_t] = 0
        last_domain: Reg[uint64_t] = 0
        reset_held: Reg[uint1_t] = 0
        fault: Reg[uint16_t] = 0
        turn: Reg[uint3_t] = 0
        busy: Reg[uint1_t[n]]
        saved: Reg[dispatch_t[m]]
        occupied: Reg[uint1_t[m]]
        sent: Reg[uint1_t[m]]
        finished: Reg[uint1_t[m]]
        owner: Reg[uint3_t[m]]
        cancelled: Reg[uint1_t[m]]
        generation: Reg[uint32_t] = 0
        rv: Reg[uint1_t[n]]
        rs: Reg[response_t[n]]
        pv: Reg[uint1_t[n]]
        pb: Reg[payload_t[n]]
        count: Reg[uint14_t[m]]
        last: Reg[uint1_t[m]]
        age: Reg[uint64_t[m]]
        request_stall: Reg[uint7_t[m]]
        response_stall: Reg[uint7_t[n]]
        payload_stall: Reg[uint7_t[n]]
        out: fabric_t
        running: uint1_t = (domain != 0) & (~fenced_reset)
        out.fault = fault
        # Expiry wins over intake/commit on this edge. Existing offered records
        # may still drain exactly once; unresolved reservations remain fenced.
        for j in range(m):
            if occupied[j] & (age[j] >= budgets[j] - 1):
                if fault == 0:
                    fault = DEADLINE
            if (request_stall[j] >= 64) & occupied[j] & (~sent[j]) & (~service_ready[j]):
                if fault == 0:
                    fault = CHANNEL_STALL
        for i in range(n):
            if ((response_stall[i] >= 64) & rv[i] & (~response_ready[i])) | ((payload_stall[i] >= 64) & pv[i] & (~payload_ready[i])):
                if fault == 0:
                    fault = CHANNEL_STALL
        accepting: uint1_t = running & (fault == 0)
        out.idle = running
        # Source binding is selected only from provisioned protected sidebands.
        app: uint32_t[n]
        inc: uint32_t[n]
        authenticated: uint1_t[n]
        status: uint8_t[n]
        destination: uint3_t[n]
        eligible: uint1_t[n]
        for i in range(n):
            out.idle = out.idle & (~busy[i])
            out.cancel_ready[i] = accepting
            out.response_valid[i] = rv[i] & running
            out.payload_valid[i] = pv[i] & running
            if rv[i] & running:
                out.response[i] = rs[i]
            if pv[i] & running:
                out.payload[i] = pb[i]
            for b in range(ns):
                if (attest[i].source == source_paths[b]) & (attest[i].endpoint == source_endpoints[b]) & uint1_t(permissions[b] >> i):
                    authenticated[i] = 1
                    app[i] = applications[b]
                    inc[i] = incarnations[b]
            status[i] = 5  # NO_ROUTE; exact sparse lookup, never suffix fallback
            for r in range(nr):
                if requests[i].destination == route_paths[r]:
                    status[i] = 0 if route_services[r] != 0 else 2
                    destination[i] = route_services[r]
                    if requests[i].endpoint_incarnation != route_inc[r]:
                        status[i] = 4
            if (requests[i].domain != domain) | (attest[i].domain != domain):
                status[i] = 4
            if ~authenticated[i]:
                status[i] = 3
            if (requests[i].version != 2) | (requests[i].transaction > 15) | (~canonical(requests[i].destination)) | (requests[i].reserved != 0) | (requests[i].opcode == 64):
                status[i] = 1
            eligible[i] = accepting & valid[i] & (~busy[i])
            if status[i] == 0:
                eligible[i] = eligible[i] & (generation != 0xffffffff)
                for j in range(m):
                    if destination[i] == j + 1:
                        eligible[i] = eligible[i] & (~occupied[j]) & admissible[j]
                    if occupied[j] & (saved[j].application == app[i]) & (saved[j].incarnation == inc[i]):
                        eligible[i] = 0
            if (generation == 0xffffffff) & (status[i] == 0):
                status[i] = 7  # ticket exhaustion; never wrap
                eligible[i] = accepting & valid[i] & (~busy[i])
        # One deterministic global admission per edge. Busy independent services
        # run concurrently; an ineligible requester never blocks another lane.
        chosen: uint1_t = 0
        for step in range(n):
            index: uint3_t = turn + step
            if index >= n:
                index = index - n
            for i in range(n):
                if (index == i) & eligible[i] & (~chosen):
                    out.request_ready[i] = 1
                    chosen = 1
        for i in range(n):
            if running:
                if rv[i] & response_ready[i]:
                    rv[i] = 0
                    if accepting:
                        busy[i] = 0
                if pv[i] & payload_ready[i]:
                    pv[i] = 0
            if accepting:
                response_stall[i] = response_stall[i] + 1 if out.response_valid[i] & (~response_ready[i]) else 0
                payload_stall[i] = payload_stall[i] + 1 if out.payload_valid[i] & (~payload_ready[i]) else 0
        for j in range(m):
            out.service_valid[j] = occupied[j] & (~sent[j]) & running
            out.service_cancel[j] = occupied[j] & cancelled[j] & running
            if occupied[j] & running:
                out.service[j] = saved[j]
            was_occupied: uint1_t = occupied[j]
            was_sent: uint1_t = sent[j]
            was_finished: uint1_t = finished[j]
            if out.service_valid[j] & service_ready[j]:
                sent[j] = 1
            if accepting:
                for i in range(n):
                    if was_occupied & (owner[j] == i):
                        if out.response_valid[i] & response_ready[i]:
                            occupied[j] = 0
                        if out.payload_valid[i] & payload_ready[i]:
                            count[j] = count[j] + 1
                            if pb[i].last != 0:
                                last[j] = 1
                        # Separate level-latched cancellation; no ordinary-slot
                        # dependency, no mutation of an offered dispatch record.
                        c = controls[i]
                        if control_valid[i] & authenticated[i] & (attest[i].source == saved[j].source) & (attest[i].domain == domain) & (c.domain == domain) & (c.version == 2) & (c.opcode == 64) & (c.transaction == saved[j].request.transaction) & (c.destination == saved[j].request.destination) & (c.endpoint_incarnation == saved[j].request.endpoint_incarnation) & (c.selector == 0) & (c.name_length == 0) & (c.name == 0) & (c.object == 0) & (c.offset == 0) & (c.length == 0) & (c.subject_application == 0) & (c.subject_incarnation == 0) & (c.rights == 0) & (c.conditions == 0) & (c.lifetime == 0) & (c.session == 0) & (c.control == 0) & (c.reserved == 0):
                            cancelled[j] = 1
                        identity: uint1_t = was_sent & (~was_finished)
                        rp = responses[j]
                        bp = payloads[j]
                        response_match: uint1_t = identity & (rp.ticket == saved[j].ticket) & (rp.response.domain == domain) & (rp.response.transaction == saved[j].request.transaction)
                        payload_match: uint1_t = identity & (bp.ticket == saved[j].ticket) & (bp.domain == domain) & (bp.payload.transaction == saved[j].request.transaction)
                        if response_match:
                            out.service_response_ready[j] = (~out.payload_valid[i]) & (~out.response_valid[i]) & (~payload_valid[j])
                        if payload_match:
                            out.service_payload_ready[j] = (~out.payload_valid[i]) & (~out.response_valid[i])
                        if payload_valid[j] & payload_match & out.service_payload_ready[j]:
                            if (bp.payload.last > 1) | last[j] | (count[j] >= 8191):
                                if fault == 0:
                                    fault = MALFORMED_FRAME
                            else:
                                pb[i] = bp.payload
                                pv[i] = 1
                        if response_valid[j] & response_match & out.service_response_ready[j]:
                            if (rp.response.version != 2) | (rp.response.reserved != 0) | (rp.response.reserved_tail != 0) | (rp.response.status > 14) | (rp.response.length != count[j]) | ((rp.response.status == 0) & (count[j] != 0) & (~last[j])):
                                if fault == 0:
                                    fault = MALFORMED_FRAME
                            else:
                                rs[i] = rp.response
                                rv[i] = 1
                                finished[j] = 1
                # Invalid private envelopes drain without acquiring any owner.
                # They cannot clear, cancel or publish into a replacement slot.
                if (~was_occupied) | (~was_sent) | was_finished | (responses[j].ticket != saved[j].ticket) | (responses[j].response.domain != domain) | (responses[j].response.transaction != saved[j].request.transaction):
                    out.service_response_ready[j] = 1
                if (~was_occupied) | (~was_sent) | was_finished | (payloads[j].ticket != saved[j].ticket) | (payloads[j].domain != domain) | (payloads[j].payload.transaction != saved[j].request.transaction):
                    out.service_payload_ready[j] = 1
                request_stall[j] = request_stall[j] + 1 if out.service_valid[j] & (~service_ready[j]) else 0
                if occupied[j]:
                    age[j] = age[j] + 1
        # Register accepted work after evaluating outputs from the old state.
        for i in range(n):
            if out.request_ready[i]:
                busy[i] = 1
                turn = 0 if i == n - 1 else i + 1
                if status[i] != 0:
                    rejection: response_t
                    rejection.version = 2
                    rejection.transaction = requests[i].transaction
                    rejection.status = status[i]
                    rejection.domain = domain
                    rs[i] = rejection
                    rv[i] = 1
                else:
                    generation = generation + 1
                    for j in range(m):
                        if destination[i] == j + 1:
                            dispatch: dispatch_t
                            dispatch.request = requests[i]
                            dispatch.source = attest[i].source
                            dispatch.application = app[i]
                            dispatch.incarnation = inc[i]
                            dispatch.ticket = generation
                            saved[j] = dispatch
                            occupied[j] = 1
                            owner[j] = i
                            sent[j] = 0
                            finished[j] = 0
                            cancelled[j] = 0
                            count[j] = 0
                            last[j] = 0
                            age[j] = 0
        if fenced_reset:
            # Caller has isolated both ends. Zero/repeated domain leaves ingress
            # disabled; global nonreuse across older resets is trusted bootstrap.
            if ~reset_held:
                domain = new_domain if (new_domain != 0) & (new_domain != last_domain) else 0
                if domain != 0:
                    last_domain = domain
            fault = 0
            turn = 0
            generation = 0
            for i in range(n):
                busy[i] = 0
                rv[i] = 0
                pv[i] = 0
                rs[i] = out.response[i]
                pb[i] = out.payload[i]
                response_stall[i] = 0
                payload_stall[i] = 0
            for j in range(m):
                occupied[j] = 0
                sent[j] = 0
                finished[j] = 0
                cancelled[j] = 0
                saved[j] = out.service[j]
                owner[j] = 0
                count[j] = 0
                last[j] = 0
                age[j] = 0
                request_stall[j] = 0
        reset_held = fenced_reset
        return out

    return crossbar, fabric_t
