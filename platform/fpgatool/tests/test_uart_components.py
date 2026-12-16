"""Native simulation of the same independent blocks used by component synthesis."""
from pathlib import Path
import sys
import unittest
import pypeline as p

sys.path[:0] = [str(Path(__file__).resolve().parents[1].parent.parent / p) for p in ("hardware/python", "hardware/boards/basys3/python", "platform/fpgatool/examples")]
from hardware.uart_transport import uart_transport, BAUD_DIV
from hardware.uart_echo_policy import uart_echo_policy
from uart_serial_fixture import DIVISOR, PAYLOAD, stimulus, verify_echo, frame


class UartComponentTests(unittest.TestCase):
    def setUp(self):
        p.sim_reset()

    def test_composed_production_echo(self):
        self.assertEqual(BAUD_DIV, DIVISOR)
        received = accepted = request = 0
        samples = []
        for level, clocks in stimulus():
            for _ in range(clocks):
                a = p.sim_call(uart_transport, p.uint1_t(level), p.uint16_t(request))
                b = p.sim_call(uart_echo_policy, p.uint16_t(received), p.uint8_t(accepted))
                received, accepted, request = int(a.received), int(a.accepted), int(b)
                samples.append(int(a.tx))
        verify_echo(samples)
        self.assertEqual(received, len(PAYLOAD)*256+PAYLOAD[-1])
        self.assertEqual(accepted, len(PAYLOAD))
        self.assertEqual(request, received)

    def test_transport_without_echo_and_mailbox(self):
        samples = []
        acks = []
        for i in range(12*DIVISOR):
            a = p.sim_call(uart_transport, p.uint1_t(1), p.uint16_t(0x7f55))
            samples.append(int(a.tx)); acks.append(int(a.accepted))
            self.assertEqual(int(a.received), 0)
        verify_echo(samples, b'\x55')
        self.assertEqual(acks[:3], [0,0,0x7f])
        self.assertTrue(all(v == 0x7f for v in acks[2:]))
        # No received byte is automatically echoed without a policy.
        for level in frame(0xa5):
            for _ in range(DIVISOR):
                a = p.sim_call(uart_transport, p.uint1_t(level), p.uint16_t(0x7f55))
                self.assertEqual(int(a.tx), 1)
        self.assertEqual(int(a.received), 0x1a5)
