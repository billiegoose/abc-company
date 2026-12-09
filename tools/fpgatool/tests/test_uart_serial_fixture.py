"""Dependency-free positive and negative tests of the shared waveform oracle."""
import ast
from pathlib import Path
import unittest

from uart_serial_fixture import DIVISOR, LEGACY_PAYLOAD, PAYLOAD, frame, verify_echo


def trace(payload=b'\x55\xa5'):
    samples = [1] * DIVISOR
    for value in payload:
        samples.extend(level for level in frame(value) for _ in range(DIVISOR))
        samples.append(1)
    samples.extend([1] * (2 * DIVISOR))
    return samples


class UartSerialFixtureTests(unittest.TestCase):
    def test_valid_complete_trace(self):
        self.assertEqual(verify_echo(trace(), b'\x55\xa5'),
                         [DIVISOR, 11 * DIVISOR + 1])

    def test_startup_low(self):
        samples = trace()
        samples[0] = 0
        with self.assertRaisesRegex(AssertionError, 'start idle-high'):
            verify_echo(samples, b'\x55\xa5')

    def test_incomplete_trailing_frame(self):
        samples = trace(b'\x55') + [0] * DIVISOR
        with self.assertRaisesRegex(AssertionError, 'incomplete frame'):
            verify_echo(samples, b'\x55\xa5')

    def test_unexpected_trailing_activity(self):
        for offset in (1, DIVISOR // 2, DIVISOR, DIVISOR + 1, 2 * DIVISOR):
            with self.subTest(offset=offset):
                samples = trace()
                samples[-offset] = 0
                with self.assertRaisesRegex(AssertionError, 'unexpected TX activity'):
                    verify_echo(samples, b'\x55\xa5')
        samples = trace() + [0] * DIVISOR
        with self.assertRaisesRegex(AssertionError, 'unexpected TX activity'):
            verify_echo(samples, b'\x55\xa5')

    def test_interframe_gap_and_initial_idle(self):
        samples = trace()
        samples[DIVISOR + 10 * DIVISOR] = 0
        with self.assertRaises(AssertionError):
            verify_echo(samples, b'\x55\xa5')
        samples = trace()
        samples[1] = 0
        with self.assertRaises(AssertionError):
            verify_echo(samples, b'\x55\xa5')

    def test_trailing_idle_duration(self):
        with self.assertRaisesRegex(AssertionError, 'insufficient trailing idle'):
            verify_echo(trace()[:21 * DIVISOR + 1], b'\x55\xa5')

    def test_idle_only(self):
        self.assertEqual(verify_echo([1] * DIVISOR, b''), [])
        with self.assertRaises(AssertionError):
            verify_echo([1] * DIVISOR + [0], b'')

    def test_existing_qualification_fixture_equivalence(self):
        # Read literal definitions without importing the hardware simulator or
        # physical qualification adapter. A changed/nonliteral definition must
        # fail closed until this equivalence test is reviewed.
        root = Path(__file__).resolve().parents[1]

        def parse(relative):
            return ast.parse((root / relative).read_text())

        def assignment(body, name):
            values = [n.value for n in body if isinstance(n, ast.Assign)
                      and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
            self.assertEqual(len(values), 1, name)
            return values[0]

        def definition(body, kind, name):
            matches = [n for n in body if isinstance(n, kind) and n.name == name]
            self.assertEqual(len(matches), 1, name)
            return matches[0]

        legacy = parse('examples/hardware/uart.py')
        self.assertEqual(DIVISOR, ast.literal_eval(assignment(legacy.body, 'BAUD_DIV')))
        tests = parse('tests/test_peripheral_demos.py')
        suite = definition(tests.body, ast.ClassDef, 'UartEchoTests')
        method = definition(suite.body, ast.FunctionDef, 'test_serial_echo_production_divisor')
        payload = assignment(method.body, 'payload')
        self.assertIsInstance(payload, ast.Call)
        self.assertEqual(ast.dump(payload.func), ast.dump(ast.Name(id='bytes', ctx=ast.Load())))
        self.assertEqual(len(payload.args), 1)
        self.assertEqual(payload.keywords, [])
        self.assertEqual(LEGACY_PAYLOAD, bytes(ast.literal_eval(payload.args[0])))
        physical = parse('qualification_physical.py')
        self.assertEqual(PAYLOAD, LEGACY_PAYLOAD + ast.literal_eval(assignment(physical.body, 'UART_PAYLOAD')))
        self.assertEqual(ast.literal_eval(assignment(physical.body, 'UART_BAUD')), 115200)
