"""Destructive runner safety tests: no hardware or broker access."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from flash_qualification import FLASH_SIZE, SCRATCH_START, SCRATCH_SIZE, FIXED_RECORD, FIXED_STIMULUS, machine_frame
from flash_write_runner import canonical, digest, execute, plan, preflight
from qualification_checks import QualificationError


class FakeTransport:
    def __init__(self, *, quad=False, failure=None):
        self.quad, self.failure = quad, failure
        self.before = b'\xff' * SCRATCH_START + bytes.fromhex('a51234d9') + b'\x7e' * (SCRATCH_SIZE-4)
        self.array = self.before
        self.registers = b'\x00\x00'
        self.events = []

    def snapshot(self, name):
        self.events.append(name)
        if self.failure == 'repeat' and name == 'repeat':
            return b'\x00'+self.array[1:], self.registers
        if self.failure == 'outside' and name == 'written':
            return b'\x00'+self.array[1:], self.registers
        if self.failure == 'registers' and name == 'written':
            return self.array, b'\x04\x00'
        if self.failure == 'reload-array' and name == 'reloaded':
            self.array = self.array[:-1]+b'\x00'
        return self.array, self.registers

    def load(self, name):
        self.events.append('load:'+name)
        if self.quad:
            self.registers = b'\x00\x02'
        return {'mode':'volatile-sram'}

    def trigger(self, stimulus):
        assert stimulus == FIXED_STIMULUS
        self.events.append('trigger')
        self.array = self.before[:SCRATCH_START]+FIXED_RECORD+b'\xff'*(SCRATCH_SIZE-4)
        if self.failure == 'save-array':
            self.array = self.array[:-1]+b'\x00'

    def query(self, name):
        self.events.append('query:'+name)
        flags = 0x19 if self.quad else 1
        if name == 'initial':
            return machine_frame(bytes.fromhex('a51234d9'), flags) if self.failure != 'initial' else b'bad'
        if name == 'save' and self.failure == 'timeout':
            raise TimeoutError('no completion proof')
        if name == 'save' and self.failure == 'save-error':
            return machine_frame(bytes.fromhex('a51234d9'), flags|2)
        if name == 'reload' and self.failure == 'reload-uart':
            return b'bad'
        return machine_frame(FIXED_RECORD, flags | (0x20 if self.quad and name == 'save' else 0))

    def restore(self, before, current):
        self.events.append('restore')
        assert before == self.before and current == self.array
        if self.failure == 'restore':
            return current, self.registers
        self.array = before
        return self.array, self.registers


class RunnerTests(unittest.TestCase):
    def run_case(self, failure=None, quad=False, wrong_authorization=False):
        t = FakeTransport(quad=quad, failure=failure)
        target = 'examples/flash-qspi-write' if quad else 'examples/flash-spi-write'
        artifact = 'a'*64
        args = (target, artifact, 'serial', '/dev/fake')
        authorized = digest(canonical(plan(*args, t.before, t.before, t.registers, quad=quad)))
        if wrong_authorization:
            authorized = '0'*64
        with TemporaryDirectory() as d, patch('flash_write_runner.set_flash_write_pending') as pending:
            if failure or wrong_authorization:
                with self.assertRaises((QualificationError, TimeoutError)):
                    execute(t, Path(d), *args, quad=quad, authorization=authorized)
            else:
                evidence = execute(t, Path(d), *args, quad=quad, authorization=authorized)
                self.assertEqual(evidence['assertion'], 'flash-scratch-persistence')
                self.assertEqual(t.before, (Path(d)/'restored.bin').read_bytes())
            return t.events, [c.args[0] for c in pending.call_args_list]

    def test_spi_and_qspi_round_trip(self):
        for quad in (False,True):
            with self.subTest(quad=quad):
                events, pending = self.run_case(quad=quad)
                self.assertEqual(events, ['backup','repeat','load:initial','query:initial','trigger','query:save','written','load:reload','query:reload','reloaded','restore'])
                self.assertEqual(pending, [True,False])

    def test_no_write_without_matching_plan(self):
        for kwargs in ({'wrong_authorization':True},{'failure':'repeat'}):
            self.assertEqual(self.run_case(**kwargs), (['backup','repeat'], []))

    def test_initial_diagnostic_mismatch_blocks_stimulus(self):
        events,pending = self.run_case('initial')
        self.assertNotIn('trigger',events)
        self.assertEqual(pending,[True])

    def test_failed_save_restores_once_and_never_reloads(self):
        for failure in ('save-error','save-array'):
            events,pending = self.run_case(failure)
            self.assertEqual(events.count('trigger'),1)
            self.assertEqual(events.count('restore'),1)
            self.assertNotIn('load:reload',events)
            self.assertEqual(pending,[True,False])

    def test_unsafe_or_uncertain_state_retains_interlock(self):
        for failure in ('timeout','outside','registers','restore'):
            events,pending = self.run_case(failure)
            self.assertEqual(events.count('trigger'),1)
            self.assertEqual(pending,[True])
            if failure != 'restore':
                self.assertNotIn('restore',events)

    def test_failed_persistence_restores_but_does_not_pass(self):
        for failure in ('reload-array','reload-uart'):
            events,pending = self.run_case(failure)
            self.assertEqual(events.count('restore'),1)
            self.assertEqual(pending,[True,False])

    def test_preexisting_fixed_value_rejected(self):
        t = FakeTransport()
        original = t.before[:SCRATCH_START]+FIXED_RECORD+t.before[SCRATCH_START+4:]
        with self.assertRaisesRegex(QualificationError,'already contains'):
            plan('examples/flash-spi-write','a'*64,'serial','port',original,original,t.registers,quad=False)

    def test_read_only_preflight(self):
        t = FakeTransport()
        with TemporaryDirectory() as d, patch('flash_write_runner.set_flash_write_pending') as pending:
            preflight(t, Path(d),'examples/flash-spi-write','a'*64,'serial','port',quad=False)
            self.assertEqual(t.events,['backup','repeat'])
            pending.assert_not_called()
            self.assertTrue((Path(d)/'backup.bin').is_file())
