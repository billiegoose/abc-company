"""Compare the shared UART mechanism against the frozen queued-echo reference."""
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import patch

import pypeline as p

sys.path[:0] = [str(Path(__file__).resolve().parents[1].parent.parent / p) for p in ("hardware/python", "hardware/boards/basys3/python", "platform/fpgatool/examples")]
from hardware import uart_mailbox
sys.path.insert(0, str(Path(__file__).resolve().parent / "reference"))
import uart
from uart_serial_fixture import stimulus


class MailboxEquivalence(unittest.TestCase):
    def compare(self, divisor, inputs):
        with patch.object(uart, 'BAUD_DIV', divisor), patch.object(uart, 'HALF_BAUD_DIV', divisor // 2):
            reference = p.hw_func(uart.uart_echo.__wrapped__)
        current = uart_mailbox.make_uart_echo(divisor)
        p.sim_reset()
        expected = [tuple(map(int, p.sim_call(reference, *row))) for row in inputs]
        p.sim_reset()
        for i, row in enumerate(inputs):
            self.assertEqual(tuple(map(int, p.sim_call(current, *row))), expected[i], f'cycle {i}, input {row}')

    def test_production_serial_and_mailbox(self):
        inputs = [(level, 0, 0) for level, n in stimulus() for _ in range(n)]
        inputs += [(1, 0xa5, 1)] * 9000 + [(1, 0x55, 2)] * 9000
        self.compare(868, inputs)

    def test_priority_framing_rollover_and_request_contention(self):
        divisor = 8
        inputs = []
        def hold(level, n, data=0, seq=0):
            inputs.extend([(level, data, seq)] * n)
        hold(1, 16)
        hold(0, 2)  # false start
        hold(1, 20)
        for value, stop, seq in ((0x41, 1, 254), (0x41, 1, 255), (0xff, 0, 0), (0x00, 1, 1), (0xa5, 1, 2)):
            for bit in [0] + [(value >> i) & 1 for i in range(8)] + [stop]:
                hold(bit, divisor, value ^ 0xff, seq)
        hold(1, 500, 0x5a, 2)
        rng = random.Random(74)
        inputs += [(rng.randrange(2), rng.randrange(256), rng.randrange(256)) for _ in range(2000)]
        self.compare(divisor, inputs)

    def test_pixel_clock_mailbox(self):
        self.compare(1289, [(1, 0xa5, 255)] * 13000 + [(1, 0x5a, 0)] * 13000)


if __name__ == '__main__':
    unittest.main()
