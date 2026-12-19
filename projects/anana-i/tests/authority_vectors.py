"""Reference-checked authority operations through the real physical-port fabric."""
from collections import Counter
from functools import lru_cache
import random
import pypeline as p
from anana_i.authority import guard_t, catalog_t
from anana_i.channels import request_t
from anana_i.crossbar import make_crossbar, attestation_t, service_response_t, service_payload_t
from anana_i.topology import address
from authority_config import TOPOLOGY
from crossbar_vectors import INPUTS as BASE_INPUTS, leaves, hex_row, terminal, byte, cancel
from test_authority import ref, frame

p.make_uint_t = lru_cache(None)(p.make_uint_t)
p.make_int_t = lru_cache(None)(p.make_int_t)
INPUTS = [(name, kind) if name not in ('admissible', 'service_ready', 'response_valid', 'payload_valid', 'responses', 'payloads') else
          (name, (service_response_t if name == 'responses' else service_payload_t if name == 'payloads' else p.uint1_t)[3])
          for name, kind in BASE_INPUTS] + [('guards', guard_t[3])]
_, RESULT = make_crossbar(TOPOLOGY, secured=True, lifecycle_sources=((3,),), inspection=False)
OUTPUTS = [('result', RESULT)]


def wire(r):
    v = {}
    for key, size in ref.LAYOUTS['request']:
        n = int(getattr(r, key))
        v[key] = n.to_bytes(size, 'little') if key in ref.BINARY or key == 'reserved' else n
    return ref.encode('request', v)


class Harness:
    def __init__(self, folder=None):
        p.sim_reset()
        self.router, _ = make_crossbar(TOPOLOGY, secured=True, lifecycle_sources=((3,),), inspection=False)
        self.domain, self.cycles = 101, 0
        self.coverage = Counter()
        self.model = ref.Broker(101)
        self.previous = None
        self.pending, self.committed = {}, set()
        self.receipts, self.bytes, self.dispatches = [], [], []
        self.last = None
        self.vectors = (folder / 'vectors.txt').open('w') if folder else None
        self.trace = (folder / 'native.txt').open('w') if folder else None
        self.reset()

    def inputs(self):
        x = {name: p.sim_zero(kind) for name, kind in INPUTS}
        x.update(response_ready=[1, 1], payload_ready=[1, 1], service_ready=[1]*3, admissible=[1]*3)
        x['attest'] = [self.attest(0), self.attest(2)]
        return x

    def attest(self, source):
        s = TOPOLOGY.sources[source]
        return attestation_t(source=address(s.path), endpoint=s.endpoint, domain=self.domain)

    def step(self, **override):
        x = self.inputs()
        x.update(override)
        out = p.sim_call(self.router, *(x[name] for name, _ in INPUTS))
        if x['fenced_reset']:
            self.pending.clear()
            self.committed.clear()
            self.previous = None
        else:
            if self.previous:
                old_x, old = self.previous
                for valid, data, ready in [('response_valid', 'response', 'response_ready'), ('payload_valid', 'payload', 'payload_ready'), ('service_valid', 'service', 'service_ready')]:
                    for i, offered in enumerate(getattr(old, valid)):
                        if offered and not old_x[ready][i]:
                            assert getattr(out, valid)[i] and getattr(old, data)[i] == getattr(out, data)[i], (self.cycles, 'unstable', valid, i)
            assert not out.service_valid[1] and not out.service_valid[2], 'administration escaped protected endpoint'
            for i in range(2):
                if out.response_valid[i] and x['response_ready'][i]:
                    assert i in self.pending, ('duplicate/unsolicited terminal', self.cycles, i)
                    self.pending.pop(i)
                    self.receipts.append((i, out.response[i]))
                    self.coverage[f'terminal_status_{int(out.response[i].status)}'] += 1
                if out.payload_valid[i]:
                    assert self.committed, ('disclosure before commit', self.cycles)
                    if x['payload_ready'][i]:
                        self.bytes.append((i, int(out.payload[i].data)))
                if out.request_ready[i]:
                    assert i not in self.pending
                    self.pending[i] = x['requests'][i]
                    self.coverage[f'port_{i}_admissions'] += 1
                if out.payload_valid[i] and not x['payload_ready'][i]:
                    self.coverage['stalled_payload'] += 1
                if out.response_valid[i] and not x['response_ready'][i]:
                    self.coverage['stalled_terminal'] += 1
            if out.service_valid[0] and x['service_ready'][0]:
                self.dispatches.append(out.service[0])
            if out.commit_ready[0] and x['guards'][0].commit and out.commit_status[0] == 0:
                self.committed.add((self.domain, int(x['guards'][0].ticket)))
            if out.payload_valid[0] or out.payload_valid[1]:
                d = out.service[0]
                assert (self.domain, int(d.ticket)) in self.committed
            self.previous = x, out
        if self.vectors:
            self.vectors.write(hex_row(x, INPUTS) + hex_row({'result': out}, OUTPUTS))
            self.trace.write(hex_row({'result': out}, OUTPUTS))
        self.cycles += 1
        self.last = out
        return out

    def reset(self, domain=101):
        self.domain = domain
        self.step(fenced_reset=1, new_domain=domain)
        self.model = ref.Broker(domain)
        self.step()
        assert self.last.policy_revision == 0 and self.last.policy_epoch == 0

    def submit(self, r, source=2, forged=None):
        x = self.inputs()
        port = 1 if source == 2 else 0
        x['requests'][port], x['valid'][port] = r, 1
        x['attest'][port] = forged if forged is not None else self.attest(source)
        for _ in range(32):
            if self.step(**x).request_ready[port]:
                return port
        raise AssertionError('authority admission watchdog')

    def receive(self, port, status):
        start = len(self.receipts)
        for _ in range(32):
            self.step()
            if len(self.receipts) != start:
                actual_port, response = self.receipts[-1]
                assert (actual_port, int(response.status)) == (port, status), (actual_port, response, port, status)
                self.step()
                return response
        raise AssertionError(('authority terminal watchdog', port, status))

    def admin(self, r, source=0, expected=None, cancel_on_effect=False):
        b = self.model
        f = ref.Fabric(b)
        for s in TOPOLOGY.sources:
            f.routes[s.path] = s.endpoint
            f.ingresses[s.path] = ((s.application, s.incarnation), s.path == (3,), s.path == (3,))
        source_path = TOPOLOGY.sources[source].path
        ingress = (4,) if source == 2 else (3,)
        wanted = 0
        try:
            if r.opcode in (16, 17, 53):
                # The inspection serializer/catalog controller are downstream
                # adapters, deliberately not substituted with raw policy RAM.
                raise ref.Fault('UNSUPPORTED')
            if not cancel_on_effect:
                ref.dispatch(f, ingress, source_path, 1, wire(r))
            else:
                wanted = 13
        except ref.Fault as e:
            wanted = ref.ABI['status'][e.name]
        if expected is not None:
            assert wanted == expected, ('bad test expectation', r, wanted, expected)
        port = self.submit(r, source)
        x = self.inputs()
        x['response_ready'] = [0, 0]
        for lane in (1, 2):
            current = b.bindings.get((2, int(r.name).to_bytes(32, 'little')[:int(r.name_length)]), bytes(16))
            x['guards'][lane] = p.sim_zero(guard_t)._replace(catalog=catalog_t(valid=1, domain=self.domain, name=r.name, current=int.from_bytes(current, 'little')))
        if cancel_on_effect:
            # CANCEL on the actual protected transition edge wins issuance.
            x['controls'][port] = cancel(p.sim_zero(__import__('anana_i.crossbar', fromlist=['dispatch_t']).dispatch_t)._replace(request=r))
            x['control_valid'][port] = 1
        self.step(**x)
        response = self.receive(port, wanted)
        assert int(response.epoch) == b.epoch
        assert int(self.last.policy_revision) == b.revision
        assert int(self.last.policy_epoch) == b.epoch
        self.coverage['reference_transitions'] += 1
        return response

    def read(self, source=2, name=b'x', obj=None, length=3, **fields):
        r = frame(1, name=name, selector=1 if obj is None else 2,
                  object=int.from_bytes(obj, 'little') if obj is not None else 0, length=length, **fields)._replace(domain=self.domain)
        before = len(self.dispatches)
        port = self.submit(r, source)
        self.step(response_ready=[0, 0])
        if len(self.dispatches) > before:
            return self.dispatches[-1]
        return port

    def commit(self, d, selected, status=0, current=None, controls=None):
        if current is None:
            key = int(d.request.name).to_bytes(32, 'little')[:int(d.request.name_length)]
            current = self.model.bindings.get((2, key), bytes(16))
        g = guard_t(catalog=catalog_t(valid=1, domain=self.domain, name=d.request.name, current=int.from_bytes(current, 'little')),
                    commit=1, ticket=d.ticket, domain=d.request.domain,
                    transaction=d.request.transaction, selected=int.from_bytes(selected, 'little'), inspection_admin=0, public_result=0)
        x = self.inputs()
        x['guards'][0] = g
        if controls:
            port = 1 if d.application == 10 else 0
            x['controls'][port], x['control_valid'][port] = controls, 1
            if port == 0:
                x['attest'][0] = self.attest(1)
        for _ in range(32):
            out = self.step(**x)
            if out.commit_ready[0]:
                assert int(out.commit_status[0]) == status, (out.commit_status, status)
                self.coverage[f'commit_status_{status}'] += 1
                return g
        raise AssertionError('authority commit watchdog')

    def finish(self, d, data=b'abc', stall=False):
        port = 1 if d.application == 10 else 0
        for index, value in enumerate(data):
            x = self.inputs()
            x['payloads'][0], x['payload_valid'][0] = byte(d, value, index == len(data)-1), 1
            for _ in range(32):
                if self.step(**x).service_payload_ready[0]:
                    break
            else:
                raise AssertionError('authority byte watchdog')
            if stall:
                for _ in range(3):
                    self.step(payload_ready=[0, 0])
        x = self.inputs()
        x['responses'][0], x['response_valid'][0] = terminal(d, len(data)), 1
        for _ in range(32):
            if self.step(**x).service_response_ready[0]:
                break
        else:
            raise AssertionError('authority response watchdog')
        if stall:
            for _ in range(3):
                self.step(response_ready=[0, 0])
        response = self.receive(port, 0)
        assert response.length == len(data)
        return response

    def provision(self):
        for app in (10, 20):
            self.admin(frame(48, subject=(app, 1)))
        a = bytes([7])*16
        self.model.bindings[(2, b'x')] = a
        return a

    def close(self):
        assert not self.pending, self.pending
        if self.vectors:
            self.vectors.close()
            self.trace.close()


def directed(h):
    a = h.provision()
    before = len(h.dispatches)
    port = h.read()
    h.receive(port, 3)
    assert len(h.dispatches) == before
    h.coverage['unauthorized_before_dispatch'] += 1
    # Two physical requester ports hold independent grants on the same value.
    for app in (10, 20):
        h.admin(frame(32, subject=(app, 1), selector=2, object=int.from_bytes(a, 'little'), rights=1))
    for source in (2, 1, 2, 1):
        d = h.read(source, obj=a)
        h.commit(d, a)
        h.finish(d, stall=True)
    h.coverage['independent_shared_readers'] += 4
    # Guessing a digest, originating name, or administrative subject confers nothing.
    for fields in (dict(obj=bytes([9])*16), dict(obj=a, name=b'alias'), dict(obj=a, subject_application=20)):
        port = h.read(**fields)
        h.receive(port, 1 if 'subject_application' in fields else 3)
    # Foreign source and stale source endpoint are denied on the physical ingress.
    for forged in (h.attest(1), h.attest(2)._replace(endpoint=99)):
        h.submit(frame(1), source=2, forged=forged)
        h.receive(1, 3)
    h.submit(frame(1)._replace(domain=100), source=2)
    h.receive(1, 4)
    h.coverage['forged_stale_identities'] += 3
    # Root is not a data reader; lifecycle privilege cannot be requested in frames.
    port = h.read(0, obj=a)
    h.receive(port, 3)
    h.admin(frame(48, subject=(30, 1)), source=2, expected=3)
    h.admin(frame(34, subject=(20, 1), rights=1))
    h.admin(frame(32, rights=1), source=1)
    h.admin(frame(32, name=b'y', rights=1), source=1, expected=3)
    h.admin(frame(32, rights=2), source=1, expected=3)
    h.admin(frame(35, subject=(20, 1)))
    h.admin(frame(32, rights=1), source=1, expected=3)
    h.coverage['scoped_non_escalating_administration'] += 1
    # Precommit revoke must disclose neither a byte nor a successful terminal.
    d = h.read(obj=a)
    h.admin(frame(33, selector=2, object=int.from_bytes(a, 'little'), rights=1))
    count = len(h.bytes)
    h.commit(d, a, status=3)
    h.receive(1, 3)
    assert len(h.bytes) == count
    h.coverage['revoked_before_commit'] += 1
    # Named selection changes before commit fence previously staged content.
    d = h.read()
    h.model.bindings[(2, b'x')] = bytes([9])*16
    h.commit(d, a, status=4)
    h.receive(1, 4)
    h.model.bindings[(2, b'x')] = a
    # Postcommit revoke and suspension preserve the exact bounded saved result.
    d = h.read()
    h.commit(d, a)
    h.admin(frame(33, rights=1))
    h.admin(frame(52, control=1))
    h.finish(d)
    h.coverage['postcommit_saved_scope'] += 1
    h.admin(frame(52))
    h.admin(frame(50, session=7))
    h.admin(frame(32, rights=1, conditions=3, lifetime=1, session=7))
    port = h.read()
    h.receive(port, 3)
    h.admin(frame(52, conditions=3))
    d = h.read()
    h.admin(frame(51, session=7))
    h.commit(d, a, status=3)
    h.receive(1, 3)
    h.admin(frame(50, session=7), expected=4)
    h.coverage['conditions_lifetime_at_commit'] += 1
    h.admin(frame(32, rights=1), cancel_on_effect=True)
    port = h.read()
    h.receive(port, 3)
    h.admin(frame(32, rights=1))
    d = h.read()
    h.commit(d, a, status=13, controls=cancel(d))
    h.receive(1, 13)
    h.coverage['cancel_wins_commit_edge'] += 1
    d = h.read()
    h.admin(frame(49))
    h.commit(d, a, status=4)
    h.receive(1, 4)
    h.admin(frame(48), expected=4)
    h.admin(frame(48, subject=(10, 2)))
    port = h.read()
    h.receive(port, 4)  # static port binding still identifies the retired incarnation
    h.coverage['retirement_tombstones'] += 1
    # Reserved/unknown functionality cannot create leases, grants or observations.
    h.admin(frame(16), expected=2)
    h.admin(frame(32, rights=32), expected=2)
    h.admin(frame(32, rights=1, conditions=4), expected=2)
    h.coverage['unsupported_features'] += 3
    h.reset(202)
    h.submit(frame(1)._replace(domain=101), source=2)
    h.receive(1, 4)
    h.coverage['fenced_domain_reset'] += 1


def randomized(h, rounds=80):
    h.reset(303)
    for app in (10, 20):
        h.admin(frame(48, subject=(app, 1))._replace(domain=h.domain))
    a = bytes([7])*16
    h.model.bindings[(2, b'x')] = a
    rng = random.Random(121)
    for _ in range(rounds):
        app = rng.choice((10, 20))
        if rng.randrange(3):
            op = rng.choice((32, 33, 52))
            fields = dict(rights=1) if op in (32, 33) else dict(conditions=rng.randrange(4), control=rng.randrange(2))
            if op == 32:
                fields['conditions'] = rng.randrange(4)
            h.admin(frame(op, subject=(app, 1), **fields)._replace(domain=h.domain))
        source, principal = (2, (10, 1)) if app == 10 else (1, (20, 1))
        allowed = h.model.authorized(principal, (2, b'x', None), 1)
        d = h.read(source)
        if allowed:
            h.commit(d, a)
            h.finish(d, stall=bool(rng.randrange(2)))
        else:
            h.receive(d, 3)
        h.coverage['randomized_rounds'] += 1


def generate(folder):
    h = Harness(folder)
    directed(h)
    randomized(h, 8)
    h.close()
    return dict(seed=121, cycles=h.cycles, coverage=dict(h.coverage))
