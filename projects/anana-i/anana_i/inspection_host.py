"""Independent host-side ABI v2 inspection decoder; never an authority importer."""
import json


class InspectionError(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise InspectionError(message)


def number(v, limit, minimum=0):
    require(type(v) is int and minimum <= v <= limit, 'integer outside ABI bounds')


def subject(v):
    require(type(v) is list and len(v) == 2, 'invalid principal')
    for n in v:
        number(n, 0xffffffff, 1)


def name(v):
    require(type(v) is str, 'invalid name')
    try:
        b = v.encode('utf-8')
    except UnicodeError as exc:
        raise InspectionError('invalid Unicode') from exc
    require(len(b) <= 32 and b'\0' not in b, 'invalid name length or NUL')


def keys(v, expected):
    require(type(v) is dict and set(v) == set(expected.split()), 'unexpected record fields')


def decode_inspection(raw, *, domain=None, epoch=None, self_subject=None):
    """Validate only a successfully completed payload, optionally against its envelope.

    Insertion order of grants/admins is significant and preserved; it is not
    reconstructible from a dump alone. Session and suspension ordering is checkable.
    """
    require(type(raw) is bytes and 0 < len(raw) <= 8191, 'inspection length')
    try:
        v = json.loads(raw.decode('ascii'))
        canonical = json.dumps(v, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('ascii')
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise InspectionError('invalid JSON') from exc
    require(raw == canonical, 'noncanonical JSON')
    keys(v, 'admins domain epoch grants revision sessions suspended version')
    number(v['version'], 2, 2)
    number(v['domain'], 0xffffffffffffffff, 1)
    number(v['revision'], 0xffffffff)
    number(v['epoch'], v['revision'])
    require(domain is None or domain == v['domain'], 'stale domain')
    require(epoch is None or epoch == v['epoch'], 'incorrect captured epoch')
    for k, limit in [('grants', 32), ('admins', 32), ('sessions', 16), ('suspended', 8)]:
        require(type(v[k]) is list and len(v[k]) <= limit, 'table bounds')
    for g in v['grants']:
        keys(g, 'conditions rights selector session subject')
        subject(g['subject'])
        number(g['rights'], 31, 1)
        number(g['conditions'], 3)
        number(g['session'], 0xffffffff)
        s = g['selector']
        require(type(s) is list and len(s) == 3, 'invalid selector')
        require(type(s[0]) is int and s[0] in (2, 5), 'invalid service')
        name(s[1])
        if s[0] == 5:
            require(s == [5, '@inspection', None] and g['rights'] == 1, 'invalid broker grant')
        elif s[2] is not None:
            require(type(s[2]) is str and len(s[2]) == 32 and all(c in '0123456789abcdef' for c in s[2]) and s[2] != '0'*32, 'invalid digest')
        require(not g['session'] or [g['subject'], g['session']] in v['sessions'], 'orphan session grant')
    for a in v['admins']:
        keys(a, 'name rights subject')
        subject(a['subject'])
        number(a['rights'], 31, 1)
        n = a['name']
        require(type(n) is list and len(n) == 2 and type(n[0]) is int and n[0] == 2, 'invalid admin scope')
        name(n[1])
    for t in v['sessions']:
        require(type(t) is list and len(t) == 2, 'invalid session')
        subject(t[0]); number(t[1], 0xffffffff, 1)
    for p in v['suspended']:
        subject(p)
    for k in ('sessions', 'suspended'):
        require(all(a < b for a, b in zip(v[k], v[k][1:])), 'unordered or duplicate records')
    principals = [g['subject'] for g in v['grants']] + [a['subject'] for a in v['admins']] + [t[0] for t in v['sessions']] + v['suspended']
    require(len({p[0] for p in principals}) == len({tuple(p) for p in principals}) <= 8, 'multiple incarnations or principal overflow')
    require(self_subject is None or all(tuple(p) == tuple(self_subject) for p in principals), 'foreign principal in self inspection')
    return v
