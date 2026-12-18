"""Independent transaction/queue oracle; no RTL helpers used for decisions."""
from dataclasses import dataclass
import pypeline as p
from anana_i.channels import response_t
from anana_i.crossbar import dispatch_t


def path_value(path):
    return int.from_bytes(bytes([len(path), *path]) + bytes(7-len(path)), 'little')


def decode(value):
    raw = int(value).to_bytes(8, 'little')
    depth = raw[0]
    if depth not in range(1, 5) or 0 in raw[1:depth+1] or any(raw[depth+1:]):
        return None
    return tuple(raw[1:depth+1])


@dataclass
class Work:
    port: int
    dispatch: object
    sent: bool = False
    finished: bool = False
    cancelled: bool = False
    delivered: int = 0
    last: bool = False
    age: int = 0


class Model:
    def __init__(self, topology, result_type):
        self.topology, self.kind = topology, result_type
        self.n, self.m = len(topology.ports), len(topology.budgets)
        self.domain = self.fault = self.turn = self.serial = self.last_domain = 0
        self.reset_held = False
        self.work = [None] * self.m
        self.busy = [False] * self.n
        self.rs = [None] * self.n
        self.pb = [None] * self.n
        self.stalls = {k: [0] * size for k, size in [('request', self.m), ('response', self.n), ('payload', self.n)]}
        self.routes = {r.path: r for r in topology.routes}
        self.sources = {s.path: s for s in topology.sources}

    def source(self, port, att):
        path = decode(att.source)
        source = self.sources.get(path)
        ingress = self.topology.ports[port]
        if source and source.endpoint == att.endpoint and (path == ingress.path or ingress.trusted and path[:len(ingress.path)] == ingress.path):
            return source
        return None

    def classification(self, i, frame, att):
        dest = decode(frame.destination)
        route = self.routes.get(dest)
        source = self.source(i, att)
        status = 5 if route is None else (2 if route.service < 0 else 0)
        if route and frame.endpoint_incarnation != route.incarnation:
            status = 4
        if frame.domain != self.domain or att.domain != self.domain:
            status = 4
        if source is None:
            status = 3
        if frame.version != 2 or frame.transaction > 15 or dest is None or frame.reserved or frame.opcode == 64:
            status = 1
        if status == 0 and self.serial == 2**32-1:
            status = 7
        return status, route, source

    def step(self, x):
        e = p.sim_zero(self.kind)._replace(fault=self.fault)
        running = bool(self.domain and not x['fenced_reset'])
        # Deadline/stall failures are independent of queue contents or readiness
        # of other clients. They preserve ownership until explicit fencing.
        for j, w in enumerate(self.work):
            if w and w.age >= self.topology.budgets[j]-1 and not self.fault:
                self.fault = 0x405
            if w and not w.sent and self.stalls['request'][j] >= 64 and not x['service_ready'][j] and not self.fault:
                self.fault = 0x404
        for i in range(self.n):
            for k, data in [('response', self.rs), ('payload', self.pb)]:
                if data[i] is not None and self.stalls[k][i] >= 64 and not x[k+'_ready'][i] and not self.fault:
                    self.fault = 0x404
        accepting = running and not self.fault
        e = e._replace(idle=int(running and not any(self.busy)))
        for i in range(self.n):
            e.cancel_ready[i] = int(accepting)
            if running and self.rs[i] is not None:
                e.response_valid[i], e.response[i] = 1, self.rs[i]
            if running and self.pb[i] is not None:
                e.payload_valid[i], e.payload[i] = 1, self.pb[i]
        selected = None
        classification = [self.classification(i, x['requests'][i], x['attest'][i]) for i in range(self.n)]
        for distance in range(self.n):
            i = (self.turn + distance) % self.n
            status, route, source = classification[i]
            eligible = accepting and x['valid'][i] and not self.busy[i]
            if status == 0:
                eligible = eligible and self.work[route.service] is None and x['admissible'][route.service]
                eligible = eligible and not any(w and (w.dispatch.application, w.dispatch.incarnation) == (source.application, source.incarnation) for w in self.work)
            if eligible:
                selected = i
                e.request_ready[i] = 1
                break
        # Compute service-facing readiness from old buffers and ownership only.
        for j, w in enumerate(self.work):
            if w and running:
                e.service_valid[j] = int(not w.sent)
                e.service_cancel[j] = int(w.cancelled)
                e.service[j] = w.dispatch
            if accepting:
                r, b = x['responses'][j], x['payloads'][j]
                match_r = w and w.sent and not w.finished and r.ticket == w.dispatch.ticket and r.response.domain == self.domain and r.response.transaction == w.dispatch.request.transaction
                match_b = w and w.sent and not w.finished and b.ticket == w.dispatch.ticket and b.domain == self.domain and b.payload.transaction == w.dispatch.request.transaction
                e.service_response_ready[j] = int(not match_r or (self.rs[w.port] is None and self.pb[w.port] is None and not x['payload_valid'][j]))
                e.service_payload_ready[j] = int(not match_b or (self.rs[w.port] is None and self.pb[w.port] is None))
        # Advance queues after computing the entire observable pre-edge state.
        for i in range(self.n):
            if running:
                if e.response_valid[i] and x['response_ready'][i]:
                    self.rs[i] = None
                    if accepting:
                        self.busy[i] = False
                if e.payload_valid[i] and x['payload_ready'][i]:
                    self.pb[i] = None
            if accepting:
                for k in ('response', 'payload'):
                    stalled = getattr(e, k+'_valid')[i] and not x[k+'_ready'][i]
                    self.stalls[k][i] = self.stalls[k][i]+1 if stalled else 0
        for j, w in enumerate(list(self.work)):
            was_sent = bool(w and w.sent)
            was_finished = bool(w and w.finished)
            if w and e.service_valid[j] and x['service_ready'][j]:
                w.sent = True
            if not accepting:
                continue
            if w:
                i = w.port
                if e.response_valid[i] and x['response_ready'][i]:
                    self.work[j] = None
                if e.payload_valid[i] and x['payload_ready'][i]:
                    w.delivered += 1
                    w.last = bool(e.payload[i].last)
                c, att = x['controls'][i], x['attest'][i]
                common = {'version', 'opcode', 'transaction', 'destination', 'endpoint_incarnation', 'domain'}
                clean = not any(getattr(c, f) for f in c._fields if f not in common)
                if x['control_valid'][i] and self.source(i, att) and att.source == w.dispatch.source and att.domain == self.domain and c.domain == self.domain and c.version == 2 and c.opcode == 64 and c.transaction == w.dispatch.request.transaction and c.destination == w.dispatch.request.destination and c.endpoint_incarnation == w.dispatch.request.endpoint_incarnation and clean:
                    w.cancelled = True
                r, b = x['responses'][j], x['payloads'][j]
                if was_sent and not was_finished:
                    if x['payload_valid'][j] and e.service_payload_ready[j] and b.domain == self.domain and b.ticket == w.dispatch.ticket and b.payload.transaction == w.dispatch.request.transaction:
                        if b.payload.last > 1 or w.last or w.delivered >= 8191:
                            self.fault = self.fault or 0x401
                        else:
                            self.pb[i] = b.payload
                    if x['response_valid'][j] and e.service_response_ready[j] and r.response.domain == self.domain and r.ticket == w.dispatch.ticket and r.response.transaction == w.dispatch.request.transaction:
                        rr = r.response
                        if rr.version != 2 or rr.reserved or rr.reserved_tail or rr.status > 14 or rr.length != w.delivered or (rr.status == 0 and w.delivered and not w.last):
                            self.fault = self.fault or 0x401
                        else:
                            self.rs[i] = rr
                            w.finished = True
                if self.work[j]:
                    w.age += 1
            stalled = e.service_valid[j] and not x['service_ready'][j]
            self.stalls['request'][j] = self.stalls['request'][j]+1 if stalled else 0
        if selected is not None:
            i = selected
            frame = x['requests'][i]
            status, route, source = classification[i]
            self.busy[i] = True
            self.turn = (i + 1) % self.n
            if status:
                self.rs[i] = p.sim_zero(response_t)._replace(version=2, transaction=frame.transaction, status=status, domain=self.domain)
            else:
                self.serial += 1
                dispatch = dispatch_t(request=frame, source=x['attest'][i].source, application=source.application, incarnation=source.incarnation, ticket=self.serial)
                self.work[route.service] = Work(i, dispatch)
        if x['fenced_reset']:
            old_domain, last_domain, was_held = self.domain, self.last_domain, self.reset_held
            self.__init__(self.topology, self.kind)
            self.last_domain = last_domain
            if was_held:
                self.domain = old_domain
            elif x['new_domain'] and x['new_domain'] != last_domain:
                self.domain = self.last_domain = int(x['new_domain'])
        self.reset_held = bool(x['fenced_reset'])
        return e
