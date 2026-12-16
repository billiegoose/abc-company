"""Independent cycle oracle for the synchronized button library."""
from pathlib import Path
import random
import sys
import unittest
import pypeline as p

sys.path[:0] = [str(Path(__file__).resolve().parents[1].parent.parent / p) for p in ("hardware/python", "hardware/boards/basys3/python", "platform/fpgatool/examples")]
from hardware.buttons import make_button


class ButtonLibrary(unittest.TestCase):
    def check_trace(self, debounce, delay, interval, raw):
        button = make_button(debounce, delay, interval)
        p.sim_reset()
        # Independent history-based model: samples are delayed by two edges.
        level = 0
        history = [0, 0]
        different = 0
        held = 0
        expected = (0, 0, 0, 0)
        for i, value in enumerate(raw):
            actual = tuple(map(int, p.sim_call(button, p.uint1_t(value))))
            self.assertEqual(actual, expected, f'cycle {i}, raw={value}')
            sample = history.pop(0)
            history.append(value)
            different = different + 1 if sample != level else 0
            pressed = released = repeat = 0
            if different == debounce:
                level = sample
                different = 0
                pressed, released = level, 1-level
                held = 0
                repeat = pressed
            elif level:
                held += 1
                repeat = int(held >= delay and (held-delay) % interval == 0)
            expected = level, pressed, released, repeat

    def test_bounce_hold_release_repeat_and_small_periods(self):
        rng = random.Random(74)
        raw = [0]*8 + [1,0,1,0] + [1]*60 + [0,1,0,1] + [0]*20 + [1]*50 + [0]*20
        raw += [rng.randrange(2) for _ in range(500)]
        for timing in ((4,7,3), (1,1,1), (2,3,5), (5,4,2)):
            with self.subTest(timing=timing):
                self.check_trace(*timing, raw)

    def test_reject_invalid_parameters(self):
        for timing in ((0,1,1),(1,0,1),(1,1,0),(-1,1,1)):
            with self.assertRaises(ValueError):
                make_button(*timing)


if __name__ == '__main__':
    unittest.main()
