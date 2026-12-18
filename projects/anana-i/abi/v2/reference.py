"""Software-only ABI v2 oracle; imports no production filesystem/RTL code.

Explicit trusted method arguments model protected controller inputs. They are not
client-supplied evidence. Codec layouts below are independent of abi.json.
"""
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
import zlib

ABI = json.loads(Path(__file__).with_name('abi.json').read_text())
L, R, O = ABI['limits'], ABI['rights'], ABI['opcodes']
LAYOUTS = {
    'request': [('version',1),('transaction',1),('opcode',1),('selector',1),
                ('destination',8),('endpoint_incarnation',4),('domain',8),
                ('name_length',1),('name',32),('object',16),('offset',4),('length',2),
                ('subject_application',4),('subject_incarnation',4),('rights',2),
                ('conditions',1),('lifetime',1),('session',4),('control',1),('reserved',32)],
    'response': [('version',1),('transaction',1),('status',1),('reserved',1),
                 ('domain',8),('length',2),('epoch',4),('reserved_tail',14)],
    'payload': [('transaction',1),('data',1),('last',1)],
    'event': [('version',1),('kind',1),('domain',8),('epoch',4),('sequence',4),
              ('name_length',1),('name',32),('object',16),('reserved',5)]}
BINARY = {'destination','name','object','reserved_tail'}


class Fault(ValueError):
    def __init__(self, name):
        self.name = name
        super().__init__(name)


def require(condition, name='MALFORMED'):
    if not condition:
        raise Fault(name)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')


def address(path):
    require(1 <= len(path) <= 4 and all(type(x) is int and 1 <= x <= 255 for x in path))
    return bytes([len(path), *path]).ljust(8, b'\0')


def path_of(raw):
    require(len(raw) == 8 and 1 <= raw[0] <= 4)
    path = tuple(raw[1:raw[0]+1])
    require(address(path) == raw)
    return path


def name_of(raw, size):
    require(0 <= size <= 32 and len(raw) == 32 and raw[size:] == bytes(32-size))
    name = raw[:size]
    try:
        name.decode('utf-8')
    except UnicodeError:
        raise Fault('MALFORMED') from None
    require(b'\0' not in name)
    return name


def blank(frame):
    return {key: bytes(n) if key in BINARY or key == 'reserved' and frame != 'response' else 0
            for key, n in LAYOUTS[frame]}


def encode(frame, values):
    require(frame in LAYOUTS and set(values) == {k for k, _ in LAYOUTS[frame]})
    output = bytearray()
    for key, size in LAYOUTS[frame]:
        value = values[key]
        binary = key in BINARY or key == 'reserved' and frame != 'response'
        if binary:
            require(type(value) is bytes and len(value) == size)
            output.extend(value)
        else:
            require(type(value) is int and 0 <= value < 1 << (8*size))
            output.extend(value.to_bytes(size, 'little'))
    raw = bytes(output)
    decode(frame, raw)
    return raw


def decode(frame, raw):
    require(frame in LAYOUTS and len(raw) == sum(n for _, n in LAYOUTS[frame]))
    values, pos = {}, 0
    for key, size in LAYOUTS[frame]:
        part = raw[pos:pos+size]
        values[key] = part if key in BINARY or key == 'reserved' and frame != 'response' else int.from_bytes(part, 'little')
        pos += size
    v = values
    if frame == 'payload':
        require(v['transaction'] < 16 and v['last'] in (0, 1))
        return v
    require(v['version'] == 2 and v['domain'] > 0)
    for key in ('reserved', 'reserved_tail'):
        if key in v:
            require(not any(v[key]) if isinstance(v[key], bytes) else v[key] == 0)
    if frame == 'event':
        name_of(v['name'], v['name_length'])
        require(v['kind'] == 1 and v['sequence'] > 0)
        return v  # reserved format only; initial dispatch cannot enable it
    require(v['transaction'] < 16)
    if frame == 'response':
        require(v['status'] in ABI['status'].values() and v['length'] <= 8191)
        return v
    path = path_of(v['destination'])
    require(v['endpoint_incarnation'] > 0)
    require(v['opcode'] in O.values(), 'UNSUPPORTED')
    op = next(k for k, val in O.items() if val == v['opcode'])
    name_of(v['name'], v['name_length'])
    allowed = {'version','transaction','opcode','destination','endpoint_incarnation','domain','reserved'}
    selectors = {'READ','OPEN_HASH','LIST','HISTORY','INSTALL','REVOKE','DELEGATE','REVOKE_ADMIN','BIND'}
    if op in selectors:
        allowed |= {'selector','name_length','name','object'}
        require(v['selector'] in (1, 2))
        if v['selector'] == 1:
            require(v['object'] == bytes(16)) if op != 'BIND' else None
        else:
            require(v['object'] != bytes(16), 'UNSUPPORTED')
        if op in ('LIST','HISTORY','DELEGATE','REVOKE_ADMIN','BIND'):
            require(v['selector'] == 1)
        if op == 'OPEN_HASH':
            require(v['selector'] == 2)
    if op in ('READ','LIST','HISTORY'):
        allowed |= {'offset','length'}
        require(v['length'] <= (8191 if op == 'READ' else 100), 'RANGE')
    if op in ('INSTALL','REVOKE','DELEGATE','REVOKE_ADMIN','REGISTER','RETIRE','BEGIN_SESSION','END_SESSION','ENVIRONMENT'):
        allowed |= {'subject_application','subject_incarnation'}
        require(v['subject_application'] > 0 and v['subject_incarnation'] > 0)
    if op in ('INSTALL','REVOKE','DELEGATE'):
        allowed.add('rights')
        require(0 < v['rights'] < 64, 'UNSUPPORTED')
        require(not v['rights'] & R['OBSERVE'], 'UNSUPPORTED')
    if op == 'REVOKE':
        require(v['rights'] & (v['rights']-1) == 0)
    if op == 'INSTALL':
        allowed |= {'conditions','lifetime','session'}
        require(v['conditions'] < 4 and v['lifetime'] in (0, 1), 'UNSUPPORTED')
        require((v['session'] > 0) == (v['lifetime'] == 1))
    if op in ('BEGIN_SESSION','END_SESSION'):
        allowed.add('session')
        require(v['session'] > 0)
    if op == 'ENVIRONMENT':
        allowed |= {'conditions','control'}
        require(v['conditions'] < 4 and v['control'] in (0, 1), 'UNSUPPORTED')
    for key in set(v) - allowed:
        require(not any(v[key]) if isinstance(v[key], bytes) else v[key] == 0)
    return v


@dataclass(frozen=True)
class Grant:
    subject: tuple
    selector: tuple  # (service, name bytes, None or exact digest bytes)
    rights: int
    conditions: int = 0
    session: int = 0  # zero = untilRevoked


class Broker:
    """Protected atomic-state oracle, deliberately bounded below the Lean profile."""
    def __init__(self, domain=1):
        require(0 < domain < 1 << 64)
        self.domain, self.root, self.picker = domain, (1, 1), (2, 1)
        self.live = {self.root, self.picker}
        self.high = {1: 1, 2: 1}
        self.session_high = {}
        self.sessions, self.signals, self.suspended = set(), {}, set()
        self.grants, self.admins, self.bindings = [], [], {}
        self.queue, self.epoch, self.revision = [], 0, 0
        self.leases = {}  # never changed by any ordinary grant/read

    def active(self, p):
        require(p in self.live, 'STALE')

    def room_to_change(self):
        require(self.revision < 0xffffffff and self.epoch < 0xffffffff, 'EXHAUSTED')

    def changed(self, invalidate=False):
        self.revision += 1
        if invalidate:
            self.epoch += 1
            self.queue.clear()

    def register(self, issuer, p):
        self.active(issuer)
        require(issuer == self.root, 'DENIED')
        require(all(type(n) is int and 0 < n <= 0xffffffff for n in p))
        require(p[1] > self.high.get(p[0], 0), 'STALE')
        require(not any(old[0] == p[0] for old in self.live), 'BUSY')
        require(len(self.live) < 8 and (p[0] in self.high or len(self.high) < 8), 'EXHAUSTED')
        self.room_to_change()
        self.live.add(p)
        self.high[p[0]] = p[1]
        self.changed()

    def retire(self, issuer, p):
        self.active(issuer)
        require(issuer == self.root, 'DENIED')
        self.active(p)
        self.room_to_change()
        self.live.remove(p)
        self.grants = [g for g in self.grants if g.subject != p]
        self.admins = [a for a in self.admins if a[0] != p]
        self.sessions = {s for s in self.sessions if s[0] != p}
        # The application incarnation high-water mark rejects this principal forever.
        # Its session high-water/signals need no separate tombstone storage.
        self.session_high.pop(p, None)
        self.signals.pop(p, None)
        self.suspended.discard(p)
        self.changed(True)

    def begin(self, p, session):
        self.active(p)
        require(0 < session <= 0xffffffff and session > self.session_high.get(p, 0), 'STALE')
        require(len(self.sessions) < 16, 'EXHAUSTED')
        self.room_to_change()
        self.session_high[p] = session
        self.sessions.add((p, session))
        self.changed()

    def end(self, p, session):
        self.room_to_change()
        self.sessions.discard((p, session))
        self.grants = [g for g in self.grants if not (g.subject == p and g.session == session and session)]
        self.changed(True)

    def environment(self, p, conditions, suspended):
        self.active(p)
        require(type(conditions) is int and 0 <= conditions < 4, 'UNSUPPORTED')
        require(type(suspended) is bool)
        require(sum(v.bit_count() for k, v in self.signals.items() if k != p) + conditions.bit_count() <= 16, 'EXHAUSTED')
        self.room_to_change()
        self.signals[p] = conditions
        if suspended:
            self.suspended.add(p)
        else:
            self.suspended.discard(p)
        self.changed(True)

    def can_admin(self, issuer, name, rights):
        return issuer in self.live and (issuer == self.root or any(
            p == issuer and n == name and rights & ~rs == 0 for p, n, rs in self.admins))

    def install(self, issuer, grant):
        self.active(grant.subject)
        service, name, obj = grant.selector
        name_of(name.ljust(32, b'\0'), len(name))
        require(service == 2 or (service, name, obj) == (5, b'@inspection', None) and issuer == self.root and grant.rights == 1, 'DENIED')
        require(0 < grant.rights < 64 and not grant.rights & R['OBSERVE'], 'UNSUPPORTED')
        require(0 <= grant.conditions < 4, 'UNSUPPORTED')
        require(self.can_admin(issuer, (service, name), grant.rights), 'DENIED')
        require(not grant.session or (grant.subject, grant.session) in self.sessions, 'DENIED')
        require(obj is None or obj != bytes(16) and self.bindings.get((service, name)) == obj, 'DENIED')
        require(len(self.grants) < 32, 'EXHAUSTED')
        self.room_to_change()
        self.grants.append(grant)
        self.changed()

    def delegate(self, issuer, subject, name, rights):
        self.active(subject)
        require(name[0] == 2 and 0 < rights < 32, 'UNSUPPORTED')
        require(self.can_admin(issuer, name, rights), 'DENIED')
        require(len(self.admins) < 32, 'EXHAUSTED')
        self.room_to_change()
        self.admins.append((subject, name, rights))
        self.changed()

    def revoke_admin(self, issuer, subject, name):
        self.active(issuer)
        require(issuer == self.root, 'DENIED')
        self.room_to_change()
        self.admins = [a for a in self.admins if not (a[0] == subject and a[1] == name)]
        self.changed()

    def authorized(self, p, selector, right):
        return p in self.live and p not in self.suspended and any(
            g.subject == p and g.selector == selector and g.rights & right == right and
            g.conditions & ~self.signals.get(p, 0) == 0 and
            (not g.session or (p, g.session) in self.sessions) for g in self.grants)

    def revoke(self, issuer, subject, selector, right):
        require(right in R.values(), 'MALFORMED')
        require(self.can_admin(issuer, selector[:2], right), 'DENIED')
        self.room_to_change()
        result = []
        for g in self.grants:
            rs = g.rights & ~right if g.subject == subject and g.selector == selector else g.rights
            if rs:
                result.append(Grant(g.subject, g.selector, rs, g.conditions, g.session))
        self.grants = result
        self.changed(True)

    def bind(self, name, obj):
        self.room_to_change()
        if obj is None:
            self.bindings.pop(name, None)
        else:
            require(len(obj) == 16 and obj != bytes(16), 'UNSUPPORTED')
            self.bindings[name] = obj
        self.changed()

    def resolve(self, p, selector, right):
        require(self.authorized(p, selector, right), 'DENIED')
        obj = selector[2] if selector[2] is not None else self.bindings.get(selector[:2])
        require(obj is not None, 'NOT_FOUND')
        return obj

    def enqueue(self, p, selector, action, value=None):
        """Future event contract only; not exposed by initial wire dispatch."""
        require(self.authorized(p, selector, action), 'DENIED')
        require(len(self.queue) < 8, 'EXHAUSTED')
        self.queue.append((p, selector, action, self.epoch, value))

    def deliver(self, p):
        for i, e in enumerate(self.queue):
            if e[0] == p and e[3] == self.epoch and self.authorized(p, e[1], e[2]):
                return self.queue.pop(i)
        raise Fault('NOT_FOUND')

    def inspect(self, p, all_records=False):
        self.active(p)
        if all_records:
            require(self.authorized(p, (5, b'@inspection', None), R['READ']), 'DENIED')
        def sel(s):
            return [s[0], s[1].decode('utf-8'), s[2].hex() if s[2] is not None else None]
        data = canonical(dict(version=2, domain=self.domain, revision=self.revision, epoch=self.epoch,
            grants=[dict(subject=g.subject, selector=sel(g.selector), rights=g.rights,
                         conditions=g.conditions, session=g.session) for g in self.grants
                    if all_records or g.subject == p],
            admins=[dict(subject=q, name=[n[0], n[1].decode('utf-8')], rights=rs)
                    for q, n, rs in self.admins if all_records or q == p],
            sessions=sorted([list(q), s] for q, s in self.sessions if all_records or q == p),
            suspended=sorted(q for q in self.suspended if all_records or q == p)))
        require(len(data) <= 8191, 'RANGE')
        return data


class Fabric:
    """Trusted provisioning data; raw requests cannot set these bindings."""
    def __init__(self, broker):
        self.broker = broker
        self.routes = {(n,): 1 for n in range(1, 7)}
        self.high = dict(self.routes)
        self.ingresses = {}  # path -> (principal, trusted-child-prefix, lifecycle)
        self.active = 0

    def authenticate(self, ingress, source, incarnation, domain):
        require(domain == self.broker.domain, 'STALE')
        require(ingress in self.ingresses and source in self.ingresses, 'DENIED')
        self.route(ingress, self.routes.get(ingress))
        self.route(source, incarnation)
        owner, trusted, _ = self.ingresses[ingress]
        require(source == ingress or trusted and source[:len(ingress)] == ingress, 'DENIED')
        p = self.ingresses[source][0]
        self.broker.active(p)
        return p

    def route(self, path, incarnation):
        address(path)
        require(all(path[:depth] in self.routes for depth in range(1, len(path)+1)), 'NO_ROUTE')
        require(self.routes[path] == incarnation, 'STALE')

    def rebind(self, prefix, paths, fenced):
        address(prefix)
        paths = set(paths)
        require(not self.active and fenced, 'BUSY')
        require(all(p[:len(prefix)] == prefix for p in paths))
        proposed = {p for p in self.routes if p[:len(prefix)] != prefix} | paths
        require(all(len(p) == 1 or p[:-1] in proposed for p in proposed))
        affected = {p for p in self.high if p[:len(prefix)] == prefix} | paths
        require(len(set(self.high) | paths) <= 32, 'EXHAUSTED')
        for p in affected:
            address(p)
            require(self.high.get(p, 0) < 0xffffffff, 'EXHAUSTED')
        for p in affected:
            self.high[p] = self.high.get(p, 0) + 1
            self.routes.pop(p, None)
            self.ingresses.pop(p, None)
        self.routes.update((p, self.high[p]) for p in paths)


class Volume:
    """Independent strict immutable MFS1 parser. No writes or legacy-reader imports."""
    def __init__(self, flash):
        require(len(flash) == 0x400000, 'RANGE')
        self.flash = bytes(flash)
        self.records = []
        require(self.flash[0x240000:0x240100] == b'MFS1\x01\x40' + b'\xff'*250, 'INVALID_HEADER')
        for slot in range(1020):
            raw = self.flash[0x240100+slot*64:0x240140+slot*64]
            if raw[63] != 0:
                continue
            n = raw[55]
            start, size = int.from_bytes(raw[17:20], 'little'), int.from_bytes(raw[20:23], 'little')
            require(n <= 32 and raw[23+n:55] == b'\xff'*(32-n) and
                    zlib.crc32(raw[:58]) == int.from_bytes(raw[58:62], 'little') and
                    raw[0] != 255 and raw[56:58] == b'\xff\xff' and raw[62] in (255,253,254) and
                    any(lo <= start < hi and start+size <= hi for lo, hi in
                        [(0x220000,0x240000),(0x250000,0x400000)]), 'CORRUPT')
            name = raw[23:23+n]
            try:
                name.decode('utf-8')
            except UnicodeError:
                raise Fault('CORRUPT') from None
            require(b'\0' not in name, 'CORRUPT')
            self.records.append(dict(slot=slot, name=name, digest=raw[1:17], start=start,
                                     size=size, status=raw[62], raw=raw))
        protected = [r for r in self.records if r['name'] in [s.encode() for s in ABI['protected_names']]]
        self.protected = {r['digest'] for r in protected}
        self.protected.update(r['digest'] for r in self.records if r['size'] and any(
            p['size'] and r['start'] < p['start']+p['size'] and p['start'] < r['start']+r['size']
            for p in protected))
        self.latest = {r['name']: r for r in self.records if r['name']}

    def allowed(self, name, digest=None):
        require(name not in [n.encode() for n in ABI['protected_names']] and
                digest not in self.protected, 'DENIED')

    def catalog(self, name, digest):
        self.allowed(name, digest)
        require(len(digest) == 16 and digest != bytes(16), 'UNSUPPORTED')
        candidates = [r for r in self.records if r['digest'] == digest and r['status'] in (255,253)]
        require(any(r['name'] == name for r in candidates), 'NOT_FOUND')
        first = candidates[0]
        content = self.flash[first['start']:first['start']+first['size']]
        for r in candidates[1:]:
            require(self.flash[r['start']:r['start']+r['size']] == content, 'HASH_CONFLICT')
        require(hashlib.blake2s(content, digest_size=16).digest() == digest, 'CORRUPT')
        return content

    def mount_bindings(self, broker):
        # Trusted boot only. Validate each binding before publishing any of them.
        updates = {}
        for name, r in self.latest.items():
            if r['status'] == 255 and r['digest'] not in self.protected and name not in [n.encode() for n in ABI['protected_names']]:
                self.catalog(name, r['digest'])
                updates[(2, name)] = r['digest']
        broker.bindings.update(updates)

    def open_hash(self, broker, p, selector):
        require(selector[0] == 2 and selector[2] is not None, 'MALFORMED')
        require(broker.authorized(p, selector, R['RESOLVE']), 'DENIED')
        data = self.catalog(selector[1], selector[2])
        return selector[2] + len(data).to_bytes(4, 'little')

    def read(self, broker, p, selector, offset, length):
        require(selector[0] == 2, 'MALFORMED')
        digest = broker.resolve(p, selector, R['READ'])
        self.allowed(selector[1], digest)
        data = self.catalog(selector[1], digest)
        require(type(offset) is int and type(length) is int and
                0 <= offset <= 0xffffffff and 0 <= length <= 8191 and
                offset + length <= len(data), 'RANGE')
        return data[offset:offset+length]

    def rows(self, broker, p, name, history, offset, count):
        selector = (2, name, None)
        require(broker.authorized(p, selector, R['HISTORY'] if history else R['LIST']) and
                broker.authorized(p, selector, R['RECORD']), 'DENIED')
        self.allowed(name)
        if history:
            rows = [r for r in self.records if r['name'] == name]
        else:
            r = self.latest.get(name)
            rows = [r] if r and r['status'] == 255 else []
        rows = [r for r in rows if r['digest'] not in self.protected]
        require(0 <= offset <= len(rows) and 0 <= count <= 100, 'RANGE')
        return b''.join(r['raw'] for r in rows[offset:offset+count])


def request_context(fabric, ingress, source, source_incarnation, raw):
    """Decode structure, authenticate, route, then select the supported service."""
    v = decode('request', raw)
    b = fabric.broker
    p = fabric.authenticate(ingress, source, source_incarnation, v['domain'])
    fabric.route(path_of(v['destination']), v['endpoint_incarnation'])
    op = next(k for k, val in O.items() if val == v['opcode'])
    expected = 2 if op in ('READ','OPEN_HASH','LIST','HISTORY') else 6 if op in ('REGISTER','RETIRE','BEGIN_SESSION','END_SESSION','ENVIRONMENT','BIND') else 5
    if op != 'CANCEL':
        require(path_of(v['destination']) == (expected,), 'UNSUPPORTED')
    return v, p


def stage_read(fabric, ingress, source, source_incarnation, raw, volume):
    """Keep verified bytes private until saved identity and READ authority commit."""
    raw = bytes(raw)  # immutable admitted request, including its route/domain
    v, p = request_context(fabric, ingress, source, source_incarnation, raw)
    require(v['opcode'] == O['READ'], 'UNSUPPORTED')
    b = fabric.broker
    selector = (2, v['name'][:v['name_length']], v['object'] if v['selector'] == 2 else None)
    digest = b.resolve(p, selector, R['READ'])
    staged = volume.read(b, p, selector, v['offset'], v['length'])

    def reauthorize():
        _, current = request_context(fabric, ingress, source, source_incarnation, raw)
        require(current == p, 'STALE')
        require(b.resolve(p, selector, R['READ']) == digest, 'STALE')

    transaction = Transaction(L['resolve_cycles'], authorize=reauthorize)
    transaction._staged = staged
    return transaction


def dispatch(fabric, ingress, source, source_incarnation, raw, volume=None):
    """Atomic adapter; READ uses the same staged authorization/transport boundary."""
    v, p = request_context(fabric, ingress, source, source_incarnation, raw)
    b = fabric.broker
    subject = (v['subject_application'], v['subject_incarnation'])
    name = v['name'][:v['name_length']]
    selector = (2, name, v['object'] if v['selector'] == 2 else None)
    op = next(k for k, val in O.items() if val == v['opcode'])
    result = b''
    if op in ('READ','OPEN_HASH','LIST','HISTORY'):
        require(volume is not None, 'UNSUPPORTED')
        if op == 'READ':
            transaction = stage_read(fabric, ingress, source, source_incarnation, raw, volume)
            transaction.advance(0, commit=True)
            require(transaction.status == 'OK', transaction.status)
            output = bytearray()
            for _ in range(v['length']):
                transaction.offer_next()
                output.append(transaction.accept_byte())
            transaction.retire()
            result = bytes(output)
        elif op == 'OPEN_HASH':
            result = volume.open_hash(b, p, selector)
        else:
            result = volume.rows(b, p, name, op == 'HISTORY', v['offset'], v['length'])
    elif op.startswith('INSPECT_'):
        result = b.inspect(p, op == 'INSPECT_ALL')
    elif op == 'INSTALL':
        b.install(p, Grant(subject, selector, v['rights'], v['conditions'], v['session']))
    elif op == 'REVOKE':
        b.revoke(p, subject, selector, v['rights'])
    elif op == 'DELEGATE':
        b.delegate(p, subject, selector[:2], v['rights'])
    elif op == 'REVOKE_ADMIN':
        b.revoke_admin(p, subject, selector[:2])
    elif op == 'CANCEL':
        raise Fault('UNSUPPORTED')  # control acceptance is handled by Scheduler.cancel
    else:
        require(fabric.ingresses[source][2] and p == b.root, 'DENIED')
        if op == 'REGISTER':
            b.register(p, subject)
        elif op == 'RETIRE':
            b.retire(p, subject)
        elif op == 'BEGIN_SESSION':
            b.begin(subject, v['session'])
        elif op == 'END_SESSION':
            b.end(subject, v['session'])
        elif op == 'ENVIRONMENT':
            b.environment(subject, v['conditions'], bool(v['control']))
        elif op == 'BIND':
            require(volume is not None, 'UNSUPPORTED')
            if v['object'] != bytes(16):
                volume.catalog(name, v['object'])
            b.bind((2, name), v['object'] if any(v['object']) else None)
    response = blank('response')
    response.update(version=2, transaction=v['transaction'], domain=b.domain,
                    length=len(result), epoch=b.epoch)
    return encode('response', response), result


class Channel:
    """One registered offered beat. Withdrawing/changing a stalled beat is illegal."""
    def __init__(self):
        self.beat, self.stalled = None, 0

    def offer(self, beat):
        require(self.beat is None, 'BUSY')
        self.beat = beat

    def step(self, ready):
        if self.beat is None:
            return None
        if ready:
            beat, self.beat, self.stalled = self.beat, None, 0
            return beat
        self.stalled += 1
        require(self.stalled <= 64, 'DEADLINE')
        return None


class Transaction:
    def __init__(self, budget, release=lambda: None, *, authorize=lambda: None):
        require(0 < budget <= L['resolve_cycles'])
        self.budget, self.release, self.authorize = budget, release, authorize
        self._staged = None
        self.cycle, self.terminal_cycle = 0, None
        self.committed, self.cancelled, self.isolated = False, False, False
        self.retired, self.reset_required, self.fault = False, False, False
        self.status, self.count, self.offered = None, 0, Channel()

    def advance(self, cycle, *, commit=False, cancel=False):
        require(cycle >= self.cycle)
        self.cycle = cycle
        if self.retired or self.reset_required:
            return
        if cancel and not self.committed:
            self.cancelled = True
        if cycle >= self.budget and not self.committed:
            self.fault = self.isolated = True
            if self.status is None:
                self.status = 'CANCELLED' if self.cancelled else 'DEADLINE'
        elif self.status is None:
            if self.cancelled:
                self.status = 'CANCELLED'
            elif commit:
                try:
                    self.authorize()
                except Fault as error:
                    self.status = error.name
                    self._staged = None
                else:
                    self.committed, self.status = True, 'OK'
        if self.status is not None and self.terminal_cycle is None:
            self.terminal_cycle = cycle
        if self.terminal_cycle is not None and cycle >= self.terminal_cycle + L['retirement_cycles']:
            self.fault = self.isolated = self.reset_required = True

    def offer_next(self):
        require(self._staged is not None and self.count < len(self._staged), 'BUSY')
        self.offer_byte(self._staged[self.count])

    def offer_byte(self, value):
        require(self.committed and self.status == 'OK' and not self.retired and not self.reset_required, 'BUSY')
        self.offered.offer(value)

    def accept_byte(self, ready=True):
        require(self.committed and self.status == 'OK' and not self.retired and not self.reset_required, 'BUSY')
        beat = self.offered.step(ready)
        if beat is not None:
            self.count += 1
        return beat

    def retire(self, fenced=False):
        require(self.status is not None and self.offered.beat is None and not self.retired and
                not self.reset_required and (not self.isolated or fenced), 'BUSY')
        require(self.status != 'OK' or self._staged is None or self.count == len(self._staged), 'BUSY')
        self.retired = True
        self._staged = None
        self.release()
        return self.status, self.count

    def reset(self, fenced):
        require(fenced, 'BUSY')
        if not self.retired:
            self.retired = True
            self._staged = None
            self.release()


class Scheduler:
    def __init__(self):
        self.pointer = 0
        self.active = {}  # principal -> (destination, transaction, Transaction)

    def admit(self, requests):
        """Each source-index maps to (principal, destination, tx, budget, capacity)."""
        require(all(type(i) is int and 0 <= i < 4 for i in requests))
        for d in range(4):
            i = (self.pointer+d) % 4
            if i not in requests:
                continue
            p, dest, tx, budget, capacity = requests[i]
            require(0 <= tx < 16)
            if p in self.active or len(self.active) == 4 or not capacity or any(dest == a[0] for a in self.active.values()):
                continue
            transaction = Transaction(budget)
            self.active[p] = (dest, tx, transaction)
            self.pointer = (i+1) % 4
            return i
        return None

    def cancel(self, principal, destination, tx, cycle):
        saved = self.active.get(principal)
        if saved and saved[:2] == (destination, tx):
            saved[2].advance(cycle, cancel=True)

    def retire(self, principal, fenced=False):
        result = self.active[principal][2].retire(fenced)
        del self.active[principal]
        return result


class ResultSink:
    """Receiver staging; nothing publishes before one exact terminal success."""
    def __init__(self, transaction):
        self.transaction = transaction
        self.data, self.last, self.closed = bytearray(), False, False

    def payload(self, transaction, value, last):
        require(transaction == self.transaction and not self.closed and not self.last)
        require(0 <= value <= 255 and last in (0, 1) and len(self.data) < 8191)
        self.data.append(value)
        self.last = bool(last)

    def terminal(self, transaction, status, length):
        require(transaction == self.transaction and not self.closed and length == len(self.data))
        require(status in ABI['status'].values())
        self.closed = True
        if status:
            self.data.clear()
            return None
        require(not self.data or self.last)
        return bytes(self.data)
