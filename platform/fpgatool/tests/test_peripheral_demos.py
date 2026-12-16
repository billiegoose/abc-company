"""Native checks of the actual peripheral blocks at production clock boundaries."""
from pathlib import Path
import sys
import unittest

import pypeline as p

sys.path[:0] = [str(Path(__file__).resolve().parents[1].parent.parent / p) for p in ("hardware/python", "hardware/boards/basys3/python", "platform/fpgatool/examples")]
from hardware.blink import make_blink
from hardware.led_chaser import led_chaser


class BlinkTests(unittest.TestCase):
    def test_half_period_and_repeated_toggle(self):
        p.sim_reset()
        blink = make_blink(100_000_000, 1)
        def tick():
            return int(p.sim_call(blink))
        self.assertEqual(tick(), 0)
        regs = next(iter(p._sim_reg_state.values()))
        # Fast-forward only the elapsed idle clocks; exercise the actual
        # counter boundary and toggle at the production threshold.
        for before, after in ((0, 1), (1, 0), (0, 1)):
            regs['counter'] = 49_999_998
            self.assertEqual(tick(), before)
            self.assertEqual(int(regs['counter']), 49_999_999)
            tick()
            self.assertEqual(int(regs['counter']), 0)
            self.assertEqual(tick(), after)

    def test_parameterized_periods(self):
        for rate, period, half in ((8, 1, 4), (10, 0.2, 1), (12, 0.5, 3), (16, 1.5, 12)):
            with self.subTest(rate=rate, period=period):
                blink = make_blink(rate, period)
                p.sim_reset()
                actual = [int(p.sim_call(blink)) for _ in range(half * 6)]
                expected = [((i + 1) // half) % 2 for i in range(half * 6)]
                self.assertEqual(actual, expected)
        for rate, period in ((0, 1), (-1, 1), (10, 0), (10, 0.1), (10, 0.3)):
            with self.assertRaises(ValueError):
                make_blink(rate, period)


class ChaserTests(unittest.TestCase):
    def setUp(self):
        p.sim_reset()
        self.tick()
        self.regs = next(iter(p._sim_reg_state.values()))

    def tick(self, switches=0, buttons=(0, 0, 0, 0, 0)):
        return p.sim_call(led_chaser, *(p.uint1_t((switches >> n) & 1) for n in range(16)),
                          *(p.uint1_t(value) for value in buttons))

    def test_led_switch_xor_and_direction_wrap(self):
        for position in range(16):
            self.regs['position'] = position
            for mask in (0, 0xffff, 0xa55a):
                result = self.tick(mask)
                actual = sum(int(getattr(result, f'ld{n}')) << n for n in range(16))
                self.assertEqual(actual, (1 << position) ^ mask)
        self.regs.update(position=15, segment_position=31, counter=9_999_999, direction_right=1)
        self.tick()
        self.assertEqual((int(self.regs['position']), int(self.regs['segment_position'])), (0, 0))
        self.regs.update(position=0, segment_position=0, counter=9_999_999, direction_right=0)
        self.tick()
        self.assertEqual((int(self.regs['position']), int(self.regs['segment_position'])), (15, 31))

    def test_speed_pause_and_scan_boundaries(self):
        for threshold, buttons in ((10_000_000, (0,0,0,0,0)), (5_000_000, (0,0,1,0,0)), (20_000_000, (0,0,0,1,0))):
            self.regs.update(position=3, counter=threshold-2, direction_right=1)
            self.tick(buttons=buttons)
            self.assertEqual(int(self.regs['position']), 3)
            self.tick(buttons=buttons)
            self.assertEqual(int(self.regs['position']), 4)
        self.regs.update(position=7, counter=9_999_999)
        self.tick(buttons=(0,0,0,0,1))
        self.assertEqual((int(self.regs['position']), int(self.regs['counter'])), (7, 0))
        for digit in range(4):
            self.regs.update(scan_digit=digit, scan_counter=0)
            result = self.tick()
            self.assertEqual(tuple(int(getattr(result, f'an{n}')) for n in range(4)), tuple(int(n != digit) for n in range(4)))
            self.regs['scan_counter'] = 24_999
            self.tick()
            self.assertEqual(int(self.regs['scan_digit']), (digit+1)%4)


class UartEchoTests(unittest.TestCase):
    def test_serial_echo_production_divisor(self):
        from hardware.uart_mailbox import uart_echo, BAUD_DIV
        p.sim_reset()
        self.assertEqual(BAUD_DIV, 868)
        samples = []
        last = None
        def hold(level, clocks):
            nonlocal last
            for _ in range(clocks):
                last = p.sim_call(uart_echo, p.uint1_t(level), p.uint8_t(0), p.uint8_t(0))
                samples.append(int(last.tx))
        hold(1, BAUD_DIV)
        payload = bytes((0x41, 0x41, 0x00, 0xff, 0xa5))
        for value in payload:
            hold(0, BAUD_DIV)
            for bit in range(8):
                hold((value >> bit) & 1, BAUD_DIV)
            hold(1, BAUD_DIV)
        hold(1, 12*BAUD_DIV)
        decoded = []
        i = 1
        while i + 10*BAUD_DIV <= len(samples):
            if samples[i-1] == 1 and samples[i] == 0:
                self.assertEqual(samples[i+BAUD_DIV//2], 0)
                value = sum(samples[i+(bit+1)*BAUD_DIV+BAUD_DIV//2] << bit for bit in range(8))
                self.assertEqual(samples[i+9*BAUD_DIV+BAUD_DIV//2], 1)
                decoded.append(value)
                i += 9*BAUD_DIV+BAUD_DIV//2
            else:
                i += 1
        self.assertEqual(bytes(decoded), payload)
        self.assertEqual(int(last.last_rx_byte), payload[-1])
        self.assertEqual(int(last.tx), 1)
