# pyright: reportInvalidTypeForm=none
"""Protected specialization of the #120 transport controller; see AUTHORITY.md.

Kept separate so the transport-only predecessor does not elaborate policy RAM or
lookup networks. Both controllers retain the same saved-owner transport contract.
"""
from pypeline import *
from anana_i.channels import request_t, response_t, payload_t
from anana_i.topology import address
from anana_i.error_codes import CHANNEL_STALL, DEADLINE, MALFORMED_FRAME
from anana_i.authority import authority_t, guard_t, admission, transition, commit_status, inspection_allowed, live
from anana_i.inspection import encoder_t, advance
from anana_i.crossbar import canonical, attestation_t, dispatch_t, service_response_t, service_payload_t


@struct
class filesystem_guard_t(NamedTuple):
    evidence: guard_t
    status: uint8_t  # sealed zero-payload error; meaningful only on commit


def make_secured_crossbar(topology, lifecycle_sources=(), inspection=True, inspection_budget=4000000,
                         filesystem=False):
    secured = 1
    filesystem = int(filesystem)
    guard_type = filesystem_guard_t if filesystem else guard_t
    inspection = int(inspection)
    topology.validate()
    if not 1 <= inspection_budget <= 4000000:
        raise ValueError("inspection deadline outside ABI bound")
    if inspection and any(s.path[0] == 3 and s.application == 1 for s in topology.sources):
        raise ValueError("optional JTAG ingress cannot be root")
    if any(path not in [s.path for s in topology.sources] for path in lifecycle_sources):
        raise ValueError('unregistered lifecycle source')
    if secured and any(r.service >= 0 and r.path not in ((2,), (5,), (6,)) for r in topology.routes):
        raise ValueError('authority profile has only FS, broker and lifecycle endpoints')
    n, m = len(topology.ports), len(topology.budgets)
    internal = tuple(int(next(r.path in ((5,), (6,)) for r in topology.routes if r.service == j)) for j in range(m))
    lifecycle_paths = tuple(address(path) for path in lifecycle_sources)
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
    if filesystem and (not inspection or any(b > 160000000000 for b in budgets)):
        raise ValueError("filesystem composition requires bounded secured profile")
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
        commit_ready: uint1_t[m]
        commit_status: uint8_t[m]
        policy_revision: uint32_t
        policy_epoch: uint32_t

    @hw_func
    def guarded_crossbar(requests: request_t[n], valid: uint1_t[n],
                 attest: attestation_t[n], controls: request_t[n], control_valid: uint1_t[n],
                 response_ready: uint1_t[n], payload_ready: uint1_t[n],
                 admissible: uint1_t[m], service_ready: uint1_t[m],
                 responses: service_response_t[m], response_valid: uint1_t[m],
                 payloads: service_payload_t[m], payload_valid: uint1_t[m],
                 new_domain: uint64_t, fenced_reset: uint1_t, guards: guard_type[m]) -> fabric_t:
        policy: Reg[authority_t]
        committed: Reg[uint1_t[m]]
        committed_epoch: Reg[uint32_t[m]]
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
        cancel_age: Reg[uint32_t[m]]
        request_stall: Reg[uint7_t[m]]
        response_stall: Reg[uint7_t[n]]
        payload_stall: Reg[uint7_t[n]]
        # A dedicated snapshot/result reservation, independent of the broker
        # mutation lane. It still consumes one of the physical requester slots.
        inspect_stage: Reg[uint3_t] = 0  # idle, preflight, committed, terminal
        inspect_owner: Reg[uint3_t]
        inspect_request: Reg[request_t]
        inspect_source: Reg[uint64_t]
        inspect_app: Reg[uint32_t]
        inspect_inc: Reg[uint32_t]
        inspect_snapshot: Reg[authority_t]
        inspect_encoder: Reg[encoder_t]
        inspect_length: Reg[uint14_t]
        inspect_sent: Reg[uint14_t]
        inspect_age: Reg[uint32_t]
        inspect_cancelled: Reg[uint1_t]
        out: fabric_t
        running: uint1_t = (domain != 0) & (~fenced_reset)
        out.fault = fault
        policy_block: uint1_t = 0
        if secured:
            out.policy_revision = policy.revision
            out.policy_epoch = policy.epoch
            for j in range(m):
                if internal[j]:
                    policy_block = policy_block | (occupied[j] & (~sent[j]))
        # Expiry wins over intake/commit on this edge. Existing offered records
        # may still drain exactly once; unresolved reservations remain fenced.
        for j in range(m):
            limit: uint64_t = budgets[j]
            if filesystem and not internal[j]:
                if committed[j] | finished[j]:
                    limit = 4000000
                elif (saved[j].request.opcode == 3) | (saved[j].request.opcode == 4):
                    limit = 4000000 if budgets[j] > 4000000 else budgets[j]
                if cancelled[j] & (~committed[j]) & (~finished[j]) & (cancel_age[j] >= 3999999) & occupied[j]:
                    if fault == 0:
                        fault = DEADLINE
            if occupied[j] & (age[j] >= limit - 1):
                if fault == 0:
                    fault = DEADLINE
            if (request_stall[j] >= 64) & occupied[j] & (~sent[j]) & (~service_ready[j]):
                if fault == 0:
                    fault = CHANNEL_STALL
        for i in range(n):
            if ((response_stall[i] >= 64) & rv[i] & (~response_ready[i])) | ((payload_stall[i] >= 64) & pv[i] & (~payload_ready[i])):
                if fault == 0:
                    fault = CHANNEL_STALL
        if inspection:
            if (inspect_stage != 0) & (inspect_age >= inspection_budget - 1):
                if fault == 0:
                    fault = DEADLINE
        accepting: uint1_t = running & (fault == 0)
        out.idle = running
        # Source binding is selected only from provisioned protected sidebands.
        app: uint32_t[n]
        inc: uint32_t[n]
        authenticated: uint1_t[n]
        status: uint8_t[n]
        destination: uint3_t[n]
        eligible: uint1_t[n]
        is_inspect: uint1_t[n]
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
            if secured & (status[i] == 0):
                status[i] = admission(policy, requests[i], app[i], inc[i])
            if inspection:
                is_inspect[i] = (requests[i].opcode == 16) | (requests[i].opcode == 17)
                if (status[i] == 0) & (requests[i].opcode == 17) & (~inspection_allowed(policy, app[i], inc[i])):
                    status[i] = 3
            eligible[i] = accepting & valid[i] & (~busy[i]) & (~policy_block)
            if status[i] == 0:
                eligible[i] = eligible[i] & (generation != 0xffffffff)
                if inspection:
                    if is_inspect[i]:
                        eligible[i] = eligible[i] & (inspect_stage == 0)
                    if (inspect_stage != 0) & (inspect_app == app[i]) & (inspect_inc == inc[i]):
                        eligible[i] = 0
                for j in range(m):
                    if (destination[i] == j + 1) & (~is_inspect[i]):
                        eligible[i] = eligible[i] & (~occupied[j]) & admissible[j]
                    if occupied[j] & (saved[j].application == app[i]) & (saved[j].incarnation == inc[i]):
                        eligible[i] = 0
            if (generation == 0xffffffff) & (status[i] == 0):
                status[i] = 7  # ticket exhaustion; never wrap
                eligible[i] = accepting & valid[i] & (~busy[i]) & (~policy_block)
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
            if out.service_valid[j] & service_ready[j] & (not (secured and internal[j])):
                sent[j] = 1
            if secured and internal[j]:
                out.service_valid[j] = 0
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
                        if secured and not internal[j]:
                            if filesystem:
                                evidence = guards[j].evidence
                            else:
                                evidence = guards[j]
                            matching_commit: uint1_t = was_sent & (~was_finished) & (~committed[j]) & (evidence.ticket == saved[j].ticket) & (evidence.domain == domain) & (evidence.transaction == saved[j].request.transaction)
                            out.commit_ready[j] = matching_commit & (~policy_block)
                            decision: uint8_t = commit_status(policy, saved[j].request, saved[j].application, saved[j].incarnation, evidence)
                            if filesystem:
                                if guards[j].status != 0:
                                    # Errors disclose no staged object. Recheck the actual
                                    # caller's grant before revealing even the error class.
                                    decision = admission(policy, saved[j].request, saved[j].application, saved[j].incarnation)
                                    if decision == 0:
                                        decision = guards[j].status
                            if inspection & (decision == 0) & (~evidence.public_result):
                                decision = 3
                            if cancelled[j]:
                                decision = 13
                            out.commit_status[j] = decision if out.commit_ready[j] else 0
                            if evidence.commit & out.commit_ready[j]:
                                if filesystem:
                                    age[j] = 0
                                if decision == 0:
                                    committed[j] = 1
                                    committed_epoch[j] = policy.epoch
                                else:
                                    denied: response_t
                                    denied.version = 2
                                    denied.domain = domain
                                    denied.transaction = saved[j].request.transaction
                                    denied.status = decision
                                    denied.epoch = policy.epoch
                                    rs[i] = denied
                                    rv[i] = 1
                                    finished[j] = 1
                        identity: uint1_t = was_sent & (~was_finished)
                        if secured:
                            identity = identity & committed[j] & (~internal[j])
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
                                if secured:
                                    rs[i].epoch = committed_epoch[j]
                                rv[i] = 1
                                finished[j] = 1
                if secured and internal[j]:
                    # Protected broker endpoint: mutation and its empty terminal are
                    # one serialized transition; no external endpoint sees this lane.
                    if occupied[j] & (~sent[j]) & accepting:
                        allowed_lifecycle: uint1_t = 0
                        for k in range(len(lifecycle_paths)):
                            allowed_lifecycle = allowed_lifecycle | (saved[j].source == lifecycle_paths[k])
                        if filesystem:
                            admin_evidence = guards[j].evidence
                        else:
                            admin_evidence = guards[j]
                        change = transition(policy, saved[j].request, saved[j].application,
                                            saved[j].incarnation, allowed_lifecycle, admin_evidence.catalog, admin_evidence.inspection_admin & uint1_t(inspection))
                        admin_status: uint8_t = change.status
                        if cancelled[j]:
                            admin_status = 13
                        else:
                            policy = change.state
                        reply: response_t
                        reply.version = 2
                        reply.domain = domain
                        reply.transaction = saved[j].request.transaction
                        reply.status = admin_status
                        reply.epoch = policy.epoch
                        for i in range(n):
                            if owner[j] == i:
                                rs[i] = reply
                                rv[i] = 1
                        sent[j] = 1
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
                    if filesystem & cancelled[j] & (~committed[j]) & (~finished[j]):
                        cancel_age[j] = cancel_age[j] + 1
        if inspection:
            if accepting & (inspect_stage != 0):
                inspect_age = inspect_age + 1
                consume: uint1_t = 0
                for i in range(n):
                    if inspect_owner == i:
                        c = controls[i]
                        if control_valid[i] & authenticated[i] & (attest[i].source == inspect_source) & (attest[i].domain == domain) & (c.domain == domain) & (c.version == 2) & (c.opcode == 64) & (c.transaction == inspect_request.transaction) & (c.destination == inspect_request.destination) & (c.endpoint_incarnation == inspect_request.endpoint_incarnation) & (c.selector == 0) & (c.name_length == 0) & (c.name == 0) & (c.object == 0) & (c.offset == 0) & (c.length == 0) & (c.subject_application == 0) & (c.subject_incarnation == 0) & (c.rights == 0) & (c.conditions == 0) & (c.lifetime == 0) & (c.session == 0) & (c.control == 0) & (c.reserved == 0):
                            inspect_cancelled = 1
                        if inspect_stage == 3:
                            if out.response_valid[i] & response_ready[i]:
                                inspect_stage = 0
                        elif inspect_stage == 1:
                            decision: uint8_t = 0
                            if inspect_cancelled:
                                decision = 13
                            elif inspect_length > 8191:
                                decision = 9
                            elif (inspect_encoder.phase == 255) & (inspect_encoder.length == 0) & (~policy_block):
                                if ~live(policy, inspect_app, inspect_inc):
                                    decision = 4
                                elif (inspect_request.opcode == 17) & (~inspection_allowed(policy, inspect_app, inspect_inc)):
                                    decision = 3
                                else:
                                    inspect_stage = 2
                                    clean_encoder: encoder_t
                                    inspect_encoder = clean_encoder
                            else:
                                consume = 1
                                inspect_length = inspect_length + uint14_t(inspect_encoder.length)
                            if decision != 0:
                                reply: response_t
                                reply.version = 2
                                reply.domain = domain
                                reply.transaction = inspect_request.transaction
                                reply.status = decision
                                reply.epoch = policy.epoch
                                rs[i] = reply
                                rv[i] = 1
                                inspect_stage = 3
                        elif inspect_stage == 2:
                            if inspect_sent == inspect_length:
                                if ~out.payload_valid[i]:
                                    reply: response_t
                                    reply.version = 2
                                    reply.domain = domain
                                    reply.transaction = inspect_request.transaction
                                    reply.length = uint16_t(inspect_length)
                                    reply.epoch = inspect_snapshot.epoch
                                    rs[i] = reply
                                    rv[i] = 1
                                    inspect_stage = 3
                            elif (~out.payload_valid[i]) | payload_ready[i]:
                                consume = 1
                                if inspect_encoder.length != 0:
                                    beat: payload_t
                                    beat.transaction = inspect_request.transaction
                                    beat.data = uint8_t(inspect_encoder.chunk)
                                    beat.last = uint8_t(inspect_sent + 1 == inspect_length)
                                    pb[i] = beat
                                    pv[i] = 1
                                    inspect_sent = inspect_sent + 1
                if consume:
                    inspect_encoder = advance(inspect_encoder, inspect_snapshot, domain, inspect_app, inspect_inc, inspect_request.opcode == 17, uint1_t(1), inspect_stage == 1)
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
                    if secured:
                        rejection.epoch = policy.epoch
                    rs[i] = rejection
                    rv[i] = 1
                elif inspection & is_inspect[i]:
                    inspect_stage = 1
                    inspect_owner = i
                    inspect_request = requests[i]
                    inspect_source = attest[i].source
                    inspect_app = app[i]
                    inspect_inc = inc[i]
                    inspect_snapshot = policy
                    initial_encoder: encoder_t
                    inspect_encoder = initial_encoder
                    inspect_length = 0
                    inspect_sent = 0
                    inspect_age = 0
                    inspect_cancelled = 0
                    generation = generation + 1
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
                            cancel_age[j] = 0
                            committed[j] = 0
        if fenced_reset:
            # Caller has isolated both ends. Zero/repeated domain leaves ingress
            # disabled; global nonreuse across older resets is trusted bootstrap.
            if ~reset_held:
                domain = new_domain if (new_domain != 0) & (new_domain != last_domain) else 0
                if domain != 0:
                    last_domain = domain
            if secured:
                clean: authority_t
                policy = clean
                policy.principals[0].application = 1
                policy.principals[0].incarnation = 1
                policy.principals[0].live = 1
                policy.principals[1].application = 2
                policy.principals[1].incarnation = 1
                policy.principals[1].live = 1
            if inspection:
                inspect_stage = 0
                cleared: authority_t
                inspect_snapshot = cleared
                zero_encoder: encoder_t
                inspect_encoder = zero_encoder
                inspect_length = 0
                inspect_sent = 0
                inspect_age = 0
                inspect_cancelled = 0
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
                committed[j] = 0
                committed_epoch[j] = 0
                sent[j] = 0
                finished[j] = 0
                cancelled[j] = 0
                saved[j] = out.service[j]
                owner[j] = 0
                count[j] = 0
                last[j] = 0
                age[j] = 0
                cancel_age[j] = 0
                request_stall[j] = 0
        reset_held = fenced_reset
        return out

    return guarded_crossbar, fabric_t
