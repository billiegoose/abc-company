"""Additional native invariants, including deliberately overdue trusted endpoints."""
from dataclasses import replace
import unittest
import pypeline as p
from anana_i.authority import authority_t, guard_t, catalog_t
from anana_i.crossbar import make_crossbar
from authority_config import TOPOLOGY
from authority_vectors import Harness
from crossbar_vectors import byte, terminal, cancel, leaves
from test_authority import Differential, frame


class AuthorityInvariants(unittest.TestCase):
    def test_policy_storage_is_bounded_and_has_no_reservations(self):
        bits = sum(width for _, width in leaves(authority_t, 'policy'))
        self.assertEqual(bits, 31632)
        self.assertLessEqual((bits+7)//8, 16384)
        self.assertEqual(set(authority_t._fields), {'principals', 'grants', 'admins', 'sessions', 'revision', 'epoch'})

    def test_no_union_of_administrative_records_or_ordinary_grants(self):
        d = Differential()
        d.apply(frame(48))
        d.apply(frame(48, subject=(20, 1)))
        for right in (1, 2):
            d.apply(frame(34, rights=right))
            d.apply(frame(32, rights=right))
        self.assertEqual(d.apply(frame(34, subject=(20, 1), rights=3), issuer=(10, 1)), 3)
        self.assertFalse(d.check((10, 1), right=3))
        self.assertTrue(d.check((10, 1), right=1))
        d.apply(frame(50, session=0xffffffff))
        self.assertEqual(d.apply(frame(50, session=0xffffffff)), 4)

    def test_no_private_service_return_can_bypass_commit_and_tickets(self):
        h = Harness()
        a = h.provision()
        h.admin(frame(32, rights=1))
        d = h.read()
        x = h.inputs()
        x['payloads'][0], x['payload_valid'][0] = byte(d, 88, 1), 1
        x['responses'][0], x['response_valid'][0] = terminal(d, 1), 1
        for _ in range(3):
            out = h.step(**x)
            self.assertFalse(any(out.payload_valid))
            self.assertFalse(any(out.response_valid))
            self.assertFalse(out.service_payload_ready[0])
            self.assertFalse(out.service_response_ready[0])
        g = guard_t(catalog=catalog_t(valid=1, domain=101, name=d.request.name, current=int.from_bytes(a, 'little')),
                    commit=1, ticket=d.ticket+1, domain=101, transaction=d.request.transaction, selected=int.from_bytes(a, 'little'), inspection_admin=0, public_result=0)
        for bad in (g, g._replace(ticket=d.ticket, domain=100), g._replace(ticket=d.ticket, transaction=15)):
            out = h.step(guards=[bad, p.sim_zero(guard_t), p.sim_zero(guard_t)])
            self.assertFalse(out.commit_ready[0])
        h.commit(d, a)
        h.finish(d)
        replacement = h.read()
        self.assertNotEqual(d.ticket, replacement.ticket)
        out = h.step(guards=[g._replace(ticket=d.ticket), p.sim_zero(guard_t), p.sim_zero(guard_t)])
        self.assertFalse(out.commit_ready[0])
        h.commit(replacement, a)
        h.finish(replacement)
        self.assertTrue(h.step().idle)
        h.close()

    def test_condition_loss_before_commit_and_cancel_after_commit(self):
        h = Harness()
        a = h.provision()
        h.admin(frame(32, rights=1, conditions=1))
        h.admin(frame(52, conditions=1))
        d = h.read()
        h.admin(frame(52, conditions=0))
        h.commit(d, a, status=3)
        h.receive(1, 3)
        h.admin(frame(52, conditions=1))
        d = h.read()
        h.commit(d, a)
        h.step(controls=[p.sim_zero(type(d.request)), cancel(d)], control_valid=[0, 1])
        h.finish(d, stall=True)
        self.assertTrue(h.step().idle)
        h.close()

    def test_deadline_fails_closed_until_fenced_reset(self):
        h = Harness()
        h.router, _ = make_crossbar(replace(TOPOLOGY, budgets=(16, 4096, 4096)), secured=True, lifecycle_sources=((3,),), inspection=False)
        p.sim_reset()
        h.reset(101)
        a = h.provision()
        h.admin(frame(32, rights=1))
        d = h.read()
        for _ in range(17):
            out = h.step()
        self.assertEqual(int(out.fault), 0x405)
        self.assertFalse(out.idle)
        self.assertIn(1, h.pending)  # timeout is not evidence of quiescence
        g = guard_t(catalog=catalog_t(valid=1, domain=101, name=d.request.name, current=int.from_bytes(a, 'little')),
                    commit=1, ticket=d.ticket, domain=101, transaction=d.request.transaction, selected=int.from_bytes(a, 'little'), inspection_admin=0, public_result=0)
        x = h.inputs()
        x['guards'][0] = g
        x['payloads'][0], x['payload_valid'][0] = byte(d, 88, 1), 1
        for _ in range(4):
            out = h.step(**x)
            self.assertFalse(out.commit_ready[0])
            self.assertFalse(any(out.payload_valid))
            self.assertFalse(any(out.response_valid))
            self.assertFalse(any(out.request_ready))
        # Explicit producer/consumer fencing is the only reset used by this fixture.
        h.reset(202)
        self.assertEqual(int(h.step().fault), 0)
        self.assertTrue(h.step().idle)
        h.close()
