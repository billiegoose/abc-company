"""Differential tests use accepted ABI semantics, never an RTL-derived oracle."""
import importlib.util
from pathlib import Path
import random
import sys
import unittest
import pypeline as p
from anana_i.authority import (authority_t, principal_t, catalog_t, transition,
                               authorized, frame_status)
from anana_i.channels import request_t
from anana_i.topology import address

spec = importlib.util.spec_from_file_location('authority_reference_v2', Path(__file__).parents[1] / 'abi/v2/reference.py')
ref = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = ref
spec.loader.exec_module(ref)


def frame(op, name=b'x', subject=(10, 1), **fields):
    name = name.encode() if isinstance(name, str) else name
    route = 2 if op <= 4 else 6 if op >= 48 else 5
    selector = op <= 4 or 32 <= op <= 35 or op == 53
    target = 32 <= op <= 35 or 48 <= op <= 52
    r = p.sim_zero(request_t)._replace(version=2, transaction=0, opcode=op,
        destination=address((route,)), endpoint_incarnation=1, domain=101,
        selector=1 if selector else 0,
        name=int.from_bytes(name, 'little') if selector else 0,
        name_length=len(name) if selector else 0,
        subject_application=subject[0] if target else 0,
        subject_incarnation=subject[1] if target else 0)
    return r._replace(**fields)


def bootstrap():
    s = p.sim_zero(authority_t)
    s.principals[0] = principal_t(application=1, incarnation=1, live=1, conditions=0, suspended=0, session_high=0)
    s.principals[1] = principal_t(application=2, incarnation=1, live=1, conditions=0, suspended=0, session_high=0)
    return s


def logical(s):
    def raw(v, n):
        return int(v).to_bytes(n, 'little')
    def name(v):
        return raw(v, 32).rstrip(b'\0')
    return dict(
        live={(int(q.application), int(q.incarnation)) for q in s.principals if q.live},
        high={int(q.application): int(q.incarnation) for q in s.principals if q.application},
        session_high={(int(q.application), int(q.incarnation)): int(q.session_high) for q in s.principals if q.live and q.session_high},
        sessions={((int(t.application), int(t.incarnation)), int(t.session)) for t in s.sessions if t.session},
        signals={(int(q.application), int(q.incarnation)): int(q.conditions) for q in s.principals if q.live and q.conditions},
        suspended={(int(q.application), int(q.incarnation)) for q in s.principals if q.live and q.suspended},
        grants=[ref.Grant((int(g.application), int(g.incarnation)), (2, name(g.name), raw(g.object, 16) if g.selector == 2 else None), int(g.rights), int(g.conditions), int(g.session)) for g in sorted(s.grants, key=lambda g: int(g.order)) if g.rights],
        admins=[((int(a.application), int(a.incarnation)), (2, name(a.name)), int(a.rights)) for a in sorted(s.admins, key=lambda a: int(a.order)) if a.rights],
        revision=int(s.revision), epoch=int(s.epoch))


class Differential:
    def __init__(self):
        p.sim_reset()
        self.state, self.model = bootstrap(), ref.Broker(101)
        self.steps = 0

    def apply(self, r, issuer=(1, 1), lifecycle=1, binding=0):
        b = self.model
        catalog = catalog_t(valid=1, domain=101, name=r.name, current=binding)
        before = logical(self.state)
        # Independent wire validation plus accepted protected transition.
        v = {}
        for field, n in ref.LAYOUTS['request']:
            number = int(getattr(r, field))
            v[field] = number.to_bytes(n, 'little') if field in ref.BINARY or field == 'reserved' else number
        expected = 0
        try:
            ref.encode('request', v)
            b.active(issuer)
            op, subject = int(r.opcode), (int(r.subject_application), int(r.subject_incarnation))
            key = int(r.name).to_bytes(32, 'little')[:int(r.name_length)]
            selector = (2, key, int(r.object).to_bytes(16, 'little') if r.selector == 2 else None)
            if op >= 48:
                ref.require(issuer == b.root and lifecycle, 'DENIED')
            if op == 32:
                b.install(issuer, ref.Grant(subject, selector, int(r.rights), int(r.conditions), int(r.session)))
            elif op == 33:
                b.revoke(issuer, subject, selector, int(r.rights))
            elif op == 34:
                b.delegate(issuer, subject, (2, key), int(r.rights))
            elif op == 35:
                b.revoke_admin(issuer, subject, (2, key))
            elif op == 48:
                b.register(issuer, subject)
            elif op == 49:
                b.retire(issuer, subject)
            elif op == 50:
                b.begin(subject, int(r.session))
            elif op == 51:
                b.end(subject, int(r.session))
            elif op == 52:
                b.environment(subject, int(r.conditions), bool(r.control))
            else:
                raise ref.Fault('UNSUPPORTED')
        except ref.Fault as e:
            expected = ref.ABI['status'][e.name]
        result = p.sim_call(transition, self.state, r, *issuer, lifecycle, catalog, 0)
        assert int(result.status) == expected, (self.steps, r, issuer, int(result.status), expected)
        self.state = result.state
        self.steps += 1
        if expected:
            assert logical(self.state) == before, ('failure mutated policy', r)
        wanted = {key: getattr(b, key) for key in before}
        wanted['signals'] = {key: value for key, value in b.signals.items() if value}
        assert logical(self.state) == wanted, (self.steps, [(k, logical(self.state)[k], wanted[k]) for k in wanted if logical(self.state)[k] != wanted[k]])
        return expected

    def check(self, subject, name=b'x', obj=None, right=1):
        r = frame(1, name, selector=1 if obj is None else 2, object=0 if obj is None else int.from_bytes(obj, 'little'))
        actual = bool(p.sim_call(authorized, self.state, r, *subject, right))
        assert actual == self.model.authorized(subject, (2, name, obj), right)
        return actual


class AuthorityTests(unittest.TestCase):
    def test_smoke(self):
        d = Differential()
        d.apply(frame(48))
        d.apply(frame(32, rights=1))
        self.assertTrue(d.check((10, 1)))

    def test_scopes_delegation_revocation_and_no_resource_ownership(self):
        d = Differential()
        for app in (10, 20, 30):
            d.apply(frame(48, subject=(app, 1)))
        d.apply(frame(34, rights=3))
        d.apply(frame(32, subject=(20, 1), rights=1), (10, 1))
        d.apply(frame(34, subject=(30, 1), rights=1), (10, 1))
        self.assertEqual(d.apply(frame(32, name=b'y', subject=(20, 1), rights=1), (10, 1)), 3)
        self.assertEqual(d.apply(frame(32, subject=(20, 1), rights=4), (10, 1)), 3)
        d.apply(frame(35))
        d.apply(frame(32, rights=1), (30, 1))
        self.assertTrue(d.check((10, 1)))
        self.assertTrue(d.check((20, 1)))
        self.assertFalse(d.check((1, 1)))
        self.assertEqual(d.model.leases, {})
        d.apply(frame(33, rights=1))
        self.assertFalse(d.check((10, 1)))
        self.assertTrue(d.check((20, 1)))

    def test_named_and_exact_object_are_independent(self):
        d = Differential()
        d.apply(frame(48))
        a, b = bytes([7])*16, bytes([9])*16
        d.model.bindings[(2, b'x')] = a
        d.apply(frame(32, rights=1, selector=2, object=int.from_bytes(a, 'little')), binding=int.from_bytes(a, 'little'))
        self.assertTrue(d.check((10, 1), obj=a))
        self.assertFalse(d.check((10, 1)))
        self.assertFalse(d.check((10, 1), name=b'alias', obj=a))
        d.model.bindings[(2, b'x')] = b
        self.assertTrue(d.check((10, 1), obj=a))
        self.assertEqual(d.apply(frame(32, rights=1, selector=2, object=int.from_bytes(a, 'little')), binding=int.from_bytes(b, 'little')), 3)
        d.apply(frame(32, rights=1))
        self.assertTrue(d.check((10, 1)))

    def test_conditions_sessions_retirement_and_tombstones(self):
        d = Differential()
        d.apply(frame(48))
        d.apply(frame(50, session=3))
        d.apply(frame(32, rights=1, conditions=3, lifetime=1, session=3))
        self.assertFalse(d.check((10, 1)))
        d.apply(frame(52, conditions=3))
        self.assertTrue(d.check((10, 1)))
        d.apply(frame(52, conditions=3, control=1))
        self.assertFalse(d.check((10, 1)))
        d.apply(frame(34, subject=(20, 1), rights=1))  # stale target, no mutation
        d.apply(frame(52, conditions=3))
        d.apply(frame(51, session=3))
        self.assertFalse(d.check((10, 1)))
        self.assertEqual(d.apply(frame(50, session=3)), 4)
        d.apply(frame(32, rights=1))
        d.apply(frame(49))
        self.assertFalse(d.check((10, 1)))
        self.assertEqual(d.apply(frame(48)), 4)
        d.apply(frame(48, subject=(10, 2)))
        self.assertFalse(d.check((10, 2)))
        d.apply(frame(49, subject=(1, 1)))
        self.assertEqual(d.apply(frame(48, subject=(1, 2))), 4)

    def test_exhaustion_is_atomic(self):
        d = Differential()
        d.apply(frame(48))
        for _ in range(32):
            d.apply(frame(32, rights=1))
        self.assertEqual(d.apply(frame(32, rights=1)), 7)
        d.apply(frame(33, rights=1))
        for i in range(32):
            d.apply(frame(34, rights=1))
        self.assertEqual(d.apply(frame(34, rights=1)), 7)
        for i in range(1, 17):
            d.apply(frame(50, session=i))
        self.assertEqual(d.apply(frame(50, session=17)), 7)
        for app in range(20, 25):
            d.apply(frame(48, subject=(app, 1)))
        self.assertEqual(d.apply(frame(48, subject=(25, 1))), 7)
        d.apply(frame(49, subject=(20, 1)))
        self.assertEqual(d.apply(frame(48, subject=(25, 1))), 7)
        d.state = d.state._replace(revision=0xffffffff)
        d.model.revision = 0xffffffff
        self.assertEqual(d.apply(frame(33, rights=1)), 7)

    def test_wire_validation_matches_independent_codec(self):
        for name in (b'', b'abc', 'hé😀'.encode(), bytes([0]), b'\xc0\x80', b'\xed\xa0\x80', b'\xf4\x90\x80\x80', b'\xe2\x82', b'\xff'):
            r = frame(32, name=name, rights=1)
            valid = True
            try:
                ref.name_of(name.ljust(32, b'\0'), len(name))
            except ref.Fault:
                valid = False
            self.assertEqual(int(p.sim_call(frame_status, r)), 0 if valid else 1)
        for r, status in [(frame(32, rights=32), 2), (frame(32, rights=1, conditions=4), 2), (frame(32, rights=1, lifetime=1), 1), (frame(1, subject_application=99), 1), (frame(1, name_length=33), 1), (frame(1, length=8192), 9), (frame(1)._replace(name=0x7800), 1), (frame(99), 2)]:
            self.assertEqual(int(p.sim_call(frame_status, r)), status, r)

    def test_seeded_differential_policy_traces(self):
        d, rng = Differential(), random.Random(121)
        for app in (10, 20, 30):
            d.apply(frame(48, subject=(app, 1)))
        for _ in range(240):
            app, key = rng.choice((10, 20, 30)), rng.choice((b'x', b'y'))
            op = rng.choice((32, 33, 34, 35, 50, 51, 52))
            fields = dict(rights=rng.choice((1, 2, 3))) if op in (32, 34) else dict(rights=rng.choice((1, 2))) if op == 33 else {}
            if op in (50, 51):
                fields['session'] = rng.randrange(1, 30)
            if op == 52:
                fields.update(conditions=rng.randrange(4), control=rng.randrange(2))
            if op == 32:
                fields['conditions'] = rng.randrange(4)
            d.apply(frame(op, name=key, subject=(app, 1), **fields))
            for principal in ((10, 1), (20, 1), (30, 1), (99, 1)):
                d.check(principal, key)


class AuthorityFabricTests(unittest.TestCase):
    def test_native_reference_routing_and_commit_boundaries(self):
        from authority_vectors import Harness, directed, randomized
        h = Harness()
        directed(h)
        randomized(h, 80)
        h.close()
        self.assertGreater(h.coverage['port_0_admissions'], 50)
        self.assertGreater(h.coverage['port_1_admissions'], 50)

    def record(self):
        self.run_worker(record=True)

    def test_emitted_hdl_and_synthesis(self):
        self.run_worker()

    def run_worker(self, record=False):
        import json
        import os
        import signal
        import subprocess
        here = Path(__file__).parent
        command = [sys.executable, str(here / 'authority_regression.py')]
        if record:
            command.append('--record')
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, start_new_session=True) as child:
            try:
                transcript, _ = child.communicate(timeout=900)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.communicate()
                self.fail('authority regression exceeded 900s process-group watchdog')
        self.assertEqual(child.returncode, 0, transcript[-18000:])
        evidence = __import__('json').loads(transcript.splitlines()[-1])
        self.assertEqual(evidence['native_sha256'], evidence['hdl_sha256'])
        self.assertEqual(evidence['coverage']['randomized_rounds'], 8)
        self.assertGreater(evidence['coverage']['reference_transitions'], 30)
        if not record:
            saved = json.loads((here / 'authority-validation.json').read_text())
            for key in ('seed', 'cycles', 'coverage', 'stimulus_sha256', 'native_sha256', 'hdl_sha256', 'compiler_sha256', 'rtl_sha256', 'synthesized_sha256'):
                self.assertEqual(evidence[key], saved[key], key)
        print(f"Authority: {evidence['cycles']} cycles; exact native/HDL/synthesis PASS")

    def test_recorded_source_identities(self):
        import hashlib
        import json
        root = Path(__file__).resolve().parents[3]
        evidence = json.loads(Path(__file__).with_name('authority-validation.json').read_text())
        for name, digest in evidence['sources'].items():
            with self.subTest(source=name):
                self.assertEqual(hashlib.sha256((root / name).read_bytes()).hexdigest(), digest)
