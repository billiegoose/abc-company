"""Offline tests of the independent bridge and one-shot UART transport."""
from contextlib import nullcontext
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import time
import unittest
from unittest.mock import Mock, patch

from flash_qualification import FLASH_SIZE, SCRATCH_START, FIXED_RECORD, FIXED_STIMULUS, machine_frame
from flash_write_transport import Bridge, Transport, wire_packet, decode_wire
from qualification_checks import QualificationError


class TransportTests(unittest.TestCase):
    def test_quad_provisioning_preserves_all_other_register_bits(self):
        for enabled in (False, True):
            for status in (0, 0x1c, 0x9c):
                for config in (0, 0x40, 0xfd):
                    before = bytes((status, (config & ~2) | (0 if enabled else 2)))
                    after = bytes((status, before[1] ^ 2))
                    bridge = Bridge(None, None, 0, StringIO())
                    bridge.identify = Mock(return_value=before)
                    bridge.registers = Mock(return_value=bytes((status | 2, before[1])))
                    bridge.idle = Mock(return_value=after)
                    bridge.exchange = Mock()
                    with patch('flash_write_transport.set_flash_write_pending') as pending:
                        self.assertEqual(bridge.set_quad_enabled(enabled), after)
                    self.assertEqual([call.args for call in bridge.exchange.call_args_list],
                                     [(0x06,), (0x01, after)])
                    self.assertEqual([call.args for call in pending.call_args_list], [(True,), (False,)])

    def test_quad_provisioning_noop_and_uncertain_write_interlock(self):
        bridge = Bridge(None, None, 0, StringIO())
        bridge.identify = Mock(return_value=b'\x1c\x42')
        bridge.exchange = Mock()
        with patch('flash_write_transport.set_flash_write_pending') as pending:
            self.assertEqual(bridge.set_quad_enabled(True), b'\x1c\x42')
            bridge.exchange.assert_not_called()
            pending.assert_not_called()
        bridge.registers = Mock(return_value=b'\x1e\x42')
        bridge.idle = Mock(return_value=b'\x1c\x42')
        with patch('flash_write_transport.set_flash_write_pending') as pending:
            with self.assertRaisesRegex(QualificationError, 'readback differs'):
                bridge.set_quad_enabled(False)
            pending.assert_called_once_with(True)
        bridge.identify.side_effect = QualificationError('unexpected JEDEC identity')
        bridge.exchange.reset_mock()
        with patch('flash_write_transport.set_flash_write_pending') as pending:
            with self.assertRaises(QualificationError):
                bridge.set_quad_enabled(False)
            bridge.exchange.assert_not_called()
            pending.assert_not_called()

    def transport(self, directory, quad=False):
        t = Transport.__new__(Transport)
        t.directory = Path(directory)
        t.recipe = SimpleNamespace(id='examples/flash-qspi-write' if quad else 'examples/flash-spi-write')
        t.deadline = time.monotonic()+60
        t.port = '/dev/fake'
        t.serial = 'fake'
        t.triggered = False
        t.firmware_idle = True
        t.bridge_active = False
        t.validate_uart = Mock()
        return t

    def test_stale_idle_frame_is_not_save_completion(self):
        for quad in (False, True):
            with self.subTest(quad=quad), TemporaryDirectory() as d:
                t = self.transport(d, quad)
                old = machine_frame(bytes.fromhex('a51234d9'), 0x19 if quad else 1)
                saved = machine_frame(FIXED_RECORD, 0x39 if quad else 1)
                uart = Mock()
                uart.write.side_effect = len
                uart.read.side_effect = [old, saved]
                uart.fileno.return_value = 7
                with patch('qualification_physical._qualification_uart',return_value=nullcontext(uart)), patch('flash_write_transport.remaining'), patch('flash_write_transport.time.sleep'), patch('flash_write_transport.run_hardware') as send:
                    t.trigger(FIXED_STIMULUS)
                    self.assertFalse(t.firmware_idle)
                    self.assertEqual(t.query('save'),saved)
                    self.assertTrue(t.firmware_idle)
                    with self.assertRaises(QualificationError):
                        t.trigger(FIXED_STIMULUS)
                self.assertEqual([c.args[0] for c in uart.write.call_args_list],[b'R',b'R'])
                send.assert_called_once()
                self.assertEqual(send.call_args.kwargs['input_data'],FIXED_STIMULUS)
                self.assertEqual(send.call_args.kwargs['pass_fds'],(7,))
                self.assertEqual((Path(d)/'stimulus.sent').read_bytes(),FIXED_STIMULUS)

    def test_partial_stimulus_cannot_be_retried(self):
        with TemporaryDirectory() as d:
            t = self.transport(d)
            uart = Mock()
            uart.fileno.return_value = 7
            with patch('qualification_physical._qualification_uart',return_value=nullcontext(uart)), patch('flash_write_transport.run_hardware',side_effect=TimeoutError('ambiguous transmission')) as send:
                with self.assertRaises(TimeoutError): t.trigger(FIXED_STIMULUS)
                with self.assertRaises(QualificationError): t.trigger(FIXED_STIMULUS)
            self.assertTrue(t.triggered)
            self.assertFalse(t.firmware_idle)
            send.assert_called_once()
            self.assertFalse((Path(d)/'stimulus.sent').exists())
            with self.assertRaisesRegex(QualificationError, 'idle not established'):
                t.snapshot('written')

    def test_malformed_diagnostic_does_not_establish_idle(self):
        with TemporaryDirectory() as d:
            t = self.transport(d)
            t.firmware_idle = False
            uart = Mock()
            uart.write.return_value = 1
            uart.read.return_value = b'F\x01'
            with patch('qualification_physical._qualification_uart',return_value=nullcontext(uart)), patch('flash_write_transport.remaining'):
                with self.assertRaises(QualificationError): t.query('save')
            self.assertFalse(t.firmware_idle)

    def test_recovery_command_bounds(self):
        bridge = Bridge(None,None,0,StringIO())
        bridge.exchange = Mock(side_effect=AssertionError('must not access flash'))
        for command,address,payload in ((0xd8,SCRATCH_START-1,b''),(0xd8,SCRATCH_START+1,b''),(0x02,FLASH_SIZE,b'x'),(0x02,SCRATCH_START+255,b'xx'),(0x02,SCRATCH_START,b'x'*241),(0x01,SCRATCH_START,b'x')):
            with self.subTest(command=command,address=address), self.assertRaises(QualificationError):
                bridge.mutate(command,address,payload)
        bridge.exchange.assert_not_called()

    def test_wire_response_layout_and_size_bounds(self):
        for n in (1,31,32,243,244):
            packet,offset = wire_packet(0x03,bytes(n),True)
            self.assertEqual(offset, 2 if n<=31 else 3)
            self.assertEqual(len(packet),(offset+n)*8+8)
            response = [False]*len(packet)
            for i in range(n):
                for j in range(8):
                    response[(offset+i)*8+1+j] = bool((i&255)&(1<<(7-j)))
            self.assertEqual(decode_wire(response,offset,n),bytes(range(n)))
        with self.assertRaises(QualificationError): wire_packet(0x03,bytes(245),True)
        with self.assertRaises(QualificationError): decode_wire([False]*8,2,1)

    def test_restore_requires_independent_snapshot_and_unchanged_prefix(self):
        with TemporaryDirectory() as d:
            t = self.transport(d)
            before = b'\xff'*FLASH_SIZE
            current = b'\x00'+before[1:]
            t.last_array = current
            t.bridge_active = True
            with patch('flash_write_transport.connect') as connect:
                with self.assertRaises(QualificationError): t.restore(before,current)
                t.bridge_active = False
                with self.assertRaises(QualificationError): t.restore(before,before)
                connect.assert_not_called()
