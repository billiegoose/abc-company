"""Independent fabric scoreboard, directed attacks and seeded stalled traffic."""
from collections import Counter
from functools import lru_cache
import random
import pypeline as p
from anana_i.channels import request_t, response_t, payload_t
from anana_i.crossbar import make_crossbar, attestation_t, service_response_t, service_payload_t
from crossbar_config import TOPOLOGY
from crossbar_model import Model, path_value

p.make_uint_t = lru_cache(None)(p.make_uint_t)
p.make_int_t = lru_cache(None)(p.make_int_t)
INPUTS = [('requests', request_t[2]), ('valid', p.uint1_t[2]),
          ('attest', attestation_t[2]), ('controls', request_t[2]),
          ('control_valid', p.uint1_t[2]), ('response_ready', p.uint1_t[2]),
          ('payload_ready', p.uint1_t[2]), ('admissible', p.uint1_t[2]),
          ('service_ready', p.uint1_t[2]), ('responses', service_response_t[2]),
          ('response_valid', p.uint1_t[2]), ('payloads', service_payload_t[2]),
          ('payload_valid', p.uint1_t[2]), ('new_domain', p.uint64_t), ('fenced_reset', p.uint1_t)]
_, RESULT = make_crossbar(TOPOLOGY)
OUTPUTS = [('result', RESULT)]
SEED, RANDOM_CYCLES = 120, 5000


def leaves(kind, prefix):
    if hasattr(kind, '_fields'):
        return [leaf for f in kind._fields for leaf in leaves(kind.__annotations__[f], prefix+'.'+f)]
    if hasattr(kind, '_elem_ctype'):
        return [leaf for i in range(kind._arr_len) for leaf in leaves(kind._elem_ctype, f'{prefix}({i})')]
    return [(prefix, kind.width)]


def values(value, kind):
    if hasattr(kind, '_fields'):
        return [v for f in kind._fields for v in values(getattr(value, f), kind.__annotations__[f])]
    if hasattr(kind, '_elem_ctype'):
        return [v for elem in value for v in values(elem, kind._elem_ctype)]
    return [int(value)]


def hex_row(mapping, ports):
    packed = bits = 0
    for name, kind in ports:
        for value, (_, width) in zip(values(mapping[name], kind), leaves(kind, name)):
            packed = (packed << width) | value
            bits += width
    return f'{packed:0{(bits+3)//4}X} \n'


def request(service=0, tx=0, domain=101, **fields):
    route = next(r for r in TOPOLOGY.routes if r.service == service)
    return p.sim_zero(request_t)._replace(version=2, opcode=1, selector=1,
        transaction=tx, destination=path_value(route.path), endpoint_incarnation=route.incarnation,
        domain=domain, **fields)


def attestation(source, domain):
    return attestation_t(source=path_value(source.path), endpoint=source.endpoint, domain=domain)


def terminal(d, length=0, status=0):
    r = p.sim_zero(response_t)._replace(version=2, transaction=d.request.transaction,
        domain=d.request.domain, length=length, status=status)
    return service_response_t(response=r, ticket=d.ticket)


def byte(d, data, last):
    return service_payload_t(payload=payload_t(transaction=d.request.transaction, data=data, last=last),
                             domain=d.request.domain, ticket=d.ticket)


def cancel(d):
    return p.sim_zero(request_t)._replace(version=2, opcode=64, transaction=d.request.transaction,
        destination=d.request.destination, endpoint_incarnation=d.request.endpoint_incarnation, domain=d.request.domain)


class Harness:
    def __init__(self, folder=None, topology=TOPOLOGY):
        p.sim_reset()
        self.router, self.kind = make_crossbar(topology)
        self.model = Model(topology, self.kind)
        self.topology, self.folder = topology, folder
        self.cycles, self.coverage = 0, Counter()
        self.previous = None
        self.vectors = (folder / 'vectors.txt').open('w') if folder else None
        self.trace = (folder / 'native.txt').open('w') if folder else None

    def inputs(self):
        n, m = self.model.n, self.model.m
        x = {name: p.sim_zero(kind) for name, kind in INPUTS}
        # Noncanonical fixture sizes are native-only checks of the same factory.
        for name in ('requests', 'valid', 'attest', 'controls', 'control_valid', 'response_ready', 'payload_ready'):
            x[name] = [p.sim_zero(dict(INPUTS)[name]._elem_ctype) for _ in range(n)]
        for name in ('admissible', 'service_ready', 'responses', 'response_valid', 'payloads', 'payload_valid'):
            x[name] = [p.sim_zero(dict(INPUTS)[name]._elem_ctype) for _ in range(m)]
        x.update(response_ready=[1]*n, payload_ready=[1]*n, service_ready=[1]*m, admissible=[1]*m)
        x['attest'] = [attestation(next(s for s in self.topology.sources if s.path == port.path), self.model.domain) for port in self.topology.ports]
        return x

    def step(self, **override):
        x = self.inputs()
        x.update(override)
        expected = self.model.step(x)
        actual = p.sim_call(self.router, *(x[name] for name, _ in INPUTS))
        assert actual == expected, (self.cycles, [(f, getattr(actual, f), getattr(expected, f)) for f in actual._fields if getattr(actual, f) != getattr(expected, f)])
        # Independently assert irrevocable offers, including the failure edge.
        if self.previous and not x['fenced_reset']:
            old_x, old = self.previous
            for name, data, ready in [('response_valid', 'response', 'response_ready'), ('payload_valid', 'payload', 'payload_ready'), ('service_valid', 'service', 'service_ready')]:
                for i, offered in enumerate(getattr(old, name)):
                    if offered and not old_x[ready][i]:
                        assert getattr(actual, name)[i] and getattr(actual, data)[i] == getattr(old, data)[i], (self.cycles, 'unstable', name, i)
        for i in range(self.model.n):
            self.coverage[f'admitted_port{i}'] += int(actual.request_ready[i])
            self.coverage[f'response_port{i}'] += int(actual.response_valid[i] and x['response_ready'][i])
            self.coverage[f'payload_stall_port{i}'] += int(actual.payload_valid[i] and not x['payload_ready'][i])
            self.coverage[f'response_stall_port{i}'] += int(actual.response_valid[i] and not x['response_ready'][i])
        self.coverage['concurrent_services'] += int(sum(w is not None for w in self.model.work) > 1)
        self.coverage['cancel_busy'] += int(any(actual.service_cancel))
        self.coverage['reset_occupied'] += int(x['fenced_reset'] and self.previous is not None and not self.previous[1].idle)
        if actual.fault:
            self.coverage[f'fault_{int(actual.fault):04x}'] += 1
        if self.vectors:
            self.vectors.write(hex_row(x, INPUTS)+hex_row({'result': actual}, OUTPUTS))
            self.trace.write(hex_row({'result': actual}, OUTPUTS))
        self.previous = (x, actual)
        self.cycles += 1
        return actual

    def reset(self, domain=None):
        self.step(fenced_reset=1, new_domain=domain or self.model.domain+101)
        self.previous = None  # isolation explicitly terminates old stability obligations

    def submit(self, port=0, frame=None, source=None):
        x = self.inputs()
        x['requests'][port] = frame if frame is not None else request(domain=self.model.domain)
        x['valid'][port] = 1
        if source:
            x['attest'][port] = attestation(source, self.model.domain)
        for _ in range(32):
            out = self.step(**x)
            if out.request_ready[port]:
                return out
        raise AssertionError('admission watchdog')

    def dispatch(self, lane):
        for _ in range(16):
            w = self.model.work[lane]
            if w and w.sent:
                return w.dispatch
            self.step()
        raise AssertionError('dispatch watchdog')

    def finish(self, lane, data=(), status=0):
        d = self.dispatch(lane)
        for i, value in enumerate(data):
            b = self.inputs()
            b['payloads'][lane] = byte(d, value, int(i == len(data)-1))
            b['payload_valid'][lane] = 1
            for _ in range(16):
                if self.step(**b).service_payload_ready[lane]:
                    break
            else:
                raise AssertionError('byte watchdog')
        x = self.inputs()
        x['responses'][lane] = terminal(d, len(data), status)
        x['response_valid'][lane] = 1
        for _ in range(16):
            if self.step(**x).service_response_ready[lane]:
                break
        else:
            raise AssertionError('terminal watchdog')
        for _ in range(16):
            self.step()
            if self.model.work[lane] is None:
                return d
        raise AssertionError('retirement watchdog')

    def close(self):
        if self.vectors:
            self.vectors.close()
            self.trace.close()


def directed(h):
    h.reset(101)
    # Exact rejection responses and no service dispatch.
    bad = [(request(domain=101)._replace(destination=path_value((255,))), 5),
           (request(domain=101)._replace(destination=0), 1),
           (request(domain=101)._replace(destination=0x0000000000010002), 1),
           (request(domain=101)._replace(destination=path_value((2,)) | (1<<56)), 1),
           (request(domain=101)._replace(destination=path_value((5, 1))), 5),
           (request(domain=101)._replace(destination=path_value((5,)), endpoint_incarnation=1), 2),
           (request(domain=101)._replace(endpoint_incarnation=2), 4),
           (request(domain=100), 4), (request(domain=101)._replace(transaction=16), 1),
           (request(domain=101)._replace(version=1), 1),
           (request(domain=101)._replace(reserved=1), 1)]
    for frame, status in bad:
        h.submit(frame=frame)
        out = h.step()
        assert out.response_valid[0] and out.response[0].status == status
        assert not any(out.service_valid)
        h.coverage[f'reject_status{status}'] += 1
    # Forged top-level, subordinate claimed on an untrusted port, stale child
    # endpoint and unauthorized out-of-prefix attestation are all denied.
    for port, source, endpoint in [(0, 1, None), (0, 2, None), (1, 0, None), (1, 2, 6)]:
        x = h.inputs()
        x['requests'][port] = request(domain=101)
        x['valid'][port] = 1
        x['attest'][port] = attestation(TOPOLOGY.sources[source], 101)
        if endpoint:
            x['attest'][port] = x['attest'][port]._replace(endpoint=endpoint)
        h.step(**x)
        out = h.step()
        assert out.response_valid[port] and out.response[port].status == 3
        h.coverage['forged_identity'] += 1
    # Administrative subject fields cannot select the caller's identity.
    h.submit(frame=request(domain=101, subject_application=999, subject_incarnation=999))
    d = h.dispatch(0)
    assert (d.application, d.incarnation) == (10, 1)
    h.finish(0)
    # Trusted subordinate source survives all four destination components.
    h.submit(1, request(1, domain=101), TOPOLOGY.sources[2])
    d = h.dispatch(1)
    assert d.source == path_value((4, 255)) and (d.application, d.incarnation) == (30, 2)
    assert d.request.destination == path_value((5, 255, 254, 253))
    h.finish(1, [17, 18, 19])
    h.coverage['deep_route_child_source'] += 1
    # Contention: admission advances round robin; no source can seize a busy
    # destination. A separate service still progresses while the first stalls.
    h.reset(202)
    a, b = request(0, 1, 202), request(0, 2, 202)
    out = h.step(requests=[a, b], valid=[1, 1])
    assert out.request_ready == [1, 0]
    for _ in range(4):
        out = h.step(requests=[a, b], valid=[0, 1])
        assert not any(out.request_ready)
    h.finish(0, [11])
    h.step(requests=[a, b], valid=[0, 1])
    assert h.model.work[0].port == 1
    old = h.finish(0, [22])
    h.coverage['arbitration'] += 1
    h.submit(0, request(0, 3, 202))
    d0 = h.dispatch(0)
    h.submit(1, request(1, 4, 202))
    d1 = h.dispatch(1)
    x = h.inputs()
    x.update(payloads=[byte(d0, 55, 1), p.sim_zero(service_payload_t)], payload_valid=[1, 0], payload_ready=[0, 1])
    h.step(**x)
    # Final byte held for the admissible 64 stalled cycles, cancellation cannot
    # retract it. The second lane completes during that stall.
    for cycle in range(64):
        x = h.inputs()
        x.update(payload_ready=[0, 1], controls=[cancel(d0), cancel(d1)], control_valid=[1, 1])
        if cycle == 0:
            x['responses'][1] = terminal(d1, status=13)
            x['response_valid'][1] = 1
        out = h.step(**x)
        assert out.payload_valid[0] and out.payload[0].data == 55 and not out.fault
        if out.response_valid[1]:
            assert out.response[1].status == 13
            h.coverage['other_service_during_stall'] += 1
    h.step()
    x = h.inputs()
    x.update(responses=[terminal(d0, 1), p.sim_zero(service_response_t)], response_valid=[1, 0])
    h.step(**x)
    h.step()
    assert h.step().idle
    # Old ticket, old domain and cross-service envelopes cannot own new work.
    h.submit(0, request(0, old.request.transaction, 202))
    new = h.dispatch(0)
    for stale in (old, d1, old._replace(request=old.request._replace(domain=101), ticket=new.ticket)):
        x = h.inputs()
        x.update(responses=[terminal(stale), p.sim_zero(service_response_t)], response_valid=[1, 0],
                 payloads=[byte(stale, 99, 1), p.sim_zero(service_payload_t)], payload_valid=[1, 0])
        out = h.step(**x)
        assert out.service_response_ready[0] and out.service_payload_ready[0]
        assert not any(out.payload_valid) and not any(out.response_valid)
        h.coverage['stale_envelope'] += 1
    h.reset(303)
    h.submit(1, request(0, new.request.transaction, 303))
    d = h.dispatch(0)
    assert d.ticket == 1
    for _ in range(3):
        x = h.inputs()
        x.update(responses=[terminal(new), p.sim_zero(service_response_t)], response_valid=[1, 0],
                 payloads=[byte(new, 99, 1), p.sim_zero(service_payload_t)], payload_valid=[1, 0])
        assert not any(h.step(**x).payload_valid)
    h.finish(0)
    h.coverage['post_reset_stale'] += 1
    # 65 stalled clocks are a first fault; existing offers drain once but the
    # reservation cannot be released by timeout or by a late terminal.
    h.submit(frame=request(domain=303))
    d = h.dispatch(0)
    x = h.inputs()
    x.update(payloads=[byte(d, 66, 1), p.sim_zero(service_payload_t)], payload_valid=[1, 0])
    h.step(**x)
    for _ in range(66):
        h.step(payload_ready=[0, 1])
    assert h.step().fault == 0x404
    out = h.step()
    assert not any(out.payload_valid) and not out.idle and not any(out.request_ready)
    # An unsent dispatch stalls, then drains exactly once after fail-stop.
    h.reset(404)
    h.submit(frame=request(domain=404))
    for _ in range(66):
        h.step(service_ready=[0, 1])
    assert h.step().fault == 0x404
    assert not any(h.step().service_valid)
    # Deadline wins against a same-edge terminal; no fabricated success.
    h.reset(505)
    h.submit(frame=request(domain=505))
    d = h.dispatch(0)
    for _ in range(1100):
        if h.model.work[0].age >= 1023:
            break
        h.step()
    else:
        raise AssertionError('deadline watchdog')
    x = h.inputs()
    x.update(responses=[terminal(d), p.sim_zero(service_response_t)], response_valid=[1, 0])
    out = h.step(**x)
    assert not out.service_response_ready[0]
    assert h.step().fault == 0x405 and h.model.work[0]
    # A malformed private terminal fails conspicuously without publication.
    h.reset(606)
    h.submit(frame=request(domain=606))
    d = h.dispatch(0)
    x = h.inputs()
    x.update(responses=[terminal(d, length=1), p.sim_zero(service_response_t)], response_valid=[1, 0])
    h.step(**x)
    out = h.step()
    assert out.fault == 0x401 and not any(out.response_valid)
    # Reusing the immediately previous reset domain keeps ingress disabled.
    h.reset(606)
    out = h.step(requests=[request(domain=606), request(domain=606)], valid=[1, 1])
    assert not out.idle and not any(out.request_ready)
    h.step()  # terminate the preceding reset assertion
    h.reset(707)
    for _ in range(3):
        out = h.step(fenced_reset=1, new_domain=707)
        assert not any(out.request_ready) and not any(out.service_valid)
    assert h.step().idle
    h.coverage['held_reset'] += 1
    # Bad controls never set a cancellation bit; duplicates of a matching
    # control are idempotent while that transaction owns its slot.
    h.submit(frame=request(domain=707))
    d = h.dispatch(0)
    for c in (cancel(d)._replace(reserved=1), cancel(d)._replace(domain=606), cancel(d)._replace(transaction=15)):
        h.step(controls=[c, p.sim_zero(request_t)], control_valid=[1, 0])
        assert not any(h.step().service_cancel)
    h.step(controls=[cancel(d), p.sim_zero(request_t)], control_valid=[1, 0],
           attest=[attestation(TOPOLOGY.sources[1], 707), attestation(TOPOLOGY.sources[1], 707)])
    assert not any(h.step().service_cancel)
    for _ in range(2):
        h.step(controls=[cancel(d), p.sim_zero(request_t)], control_valid=[1, 0])
    assert h.step().service_cancel[0]
    h.finish(0, status=13)
    h.coverage['control_validation'] += 1


def randomized(h):
    rng = random.Random(SEED)
    pending = [None, None]
    actors = [None, None]
    serial = 0
    for cycle in range(RANDOM_CYCLES + 256):
        tail = cycle >= RANDOM_CYCLES
        x = h.inputs()
        x.update(response_ready=[int(tail or cycle%17 >= 5), int(tail or cycle%19 >= 6)],
                 payload_ready=[int(tail or cycle%23 >= 8), int(tail or cycle%29 >= 9)],
                 service_ready=[int(tail or cycle%13 >= 3), int(tail or cycle%11 >= 2)],
                 admissible=[int(tail or cycle%31 >= 7), int(tail or cycle%37 >= 5)])
        for i in range(2):
            if pending[i] is None and not tail and rng.random() < .65:
                src = TOPOLOGY.sources[0 if i == 0 else rng.choice([1, 2])]
                frame = request(rng.randrange(2), serial%16, h.model.domain)
                serial += 1
                if rng.random() < .13:
                    frame = frame._replace(destination=path_value((255,)))
                pending[i] = (frame, attestation(src, h.model.domain))
            if pending[i]:
                x['requests'][i], x['attest'][i] = pending[i]
                x['valid'][i] = 1
        for j, actor in enumerate(actors):
            if actor is None:
                continue
            d, data, cursor, delay, status = actor
            if delay:
                actor[3] -= 1
                if delay > 1 and rng.random() < .3:
                    port = h.model.work[j].port
                    x['controls'][port], x['control_valid'][port] = cancel(d), 1
                    if pending[port] is None:
                        src = next(s for s in TOPOLOGY.sources if path_value(s.path) == d.source)
                        x['attest'][port] = attestation(src, h.model.domain)
                continue
            if cursor < len(data):
                x['payloads'][j] = byte(d, data[cursor], int(cursor == len(data)-1))
                x['payload_valid'][j] = 1
            else:
                x['responses'][j] = terminal(d, len(data), status)
                x['response_valid'][j] = 1
        out = h.step(**x)
        assert not out.fault, ('unexpected random fault', cycle, out.fault)
        for i in range(2):
            if out.request_ready[i]:
                pending[i] = None
        for j, actor in enumerate(actors):
            if out.service_valid[j] and x['service_ready'][j]:
                d = out.service[j]
                data = [rng.randrange(256) for _ in range(rng.randrange(9))]
                actors[j] = [d, data, 0, rng.randrange(2, 12), 0]
            elif actor:
                if out.service_cancel[j] and actor[3] > 0:
                    actor[1], actor[4] = [], 13
                if x['payload_valid'][j] and out.service_payload_ready[j]:
                    actor[2] += 1
                if x['response_valid'][j] and out.service_response_ready[j]:
                    actors[j] = None
    assert not any(pending) and not any(actors) and not any(h.model.work) and not any(h.model.busy), 'random drain watchdog'
    assert h.step().idle


def generate(folder):
    h = Harness(folder)
    try:
        directed(h)
        randomized(h)
        for key in ('forged_identity', 'arbitration', 'other_service_during_stall', 'deep_route_child_source',
                    'stale_envelope', 'post_reset_stale', 'concurrent_services', 'cancel_busy',
                    'reset_occupied', 'held_reset', 'control_validation', 'fault_0401', 'fault_0404', 'fault_0405',
                    'response_port0', 'response_port1', 'payload_stall_port0', 'payload_stall_port1',
                    'response_stall_port0', 'response_stall_port1'):
            assert h.coverage[key] > 0, ('missing coverage', key)
        return dict(seed=SEED, randomized_cycles=RANDOM_CYCLES, cycles=h.cycles, coverage=dict(h.coverage))
    finally:
        h.close()
