"""Cycle vectors from the unchanged Pypeline chaser, including production boundaries."""
from pathlib import Path
import sys

import pypeline as p

root = Path(sys.argv[1])
sys.path.insert(0, str(root / 'tools/fpgatool/examples'))
from hardware.led_chaser import led_chaser
from hardware.buttons import make_button


def tick(mask, controls):
    return p.sim_call(led_chaser, *(p.uint1_t(mask >> i & 1) for i in range(16)),
                      *(p.uint1_t(controls >> i & 1) for i in range(5)))


def vector(position, counter, direction, digit, scan, mask, controls):
    regs.update(position=position % 16, segment_position=position, counter=counter,
                direction_right=direction, scan_digit=digit, scan_counter=scan)
    r = tick(mask, controls)
    led = sum(int(getattr(r, f'ld{i}')) << i for i in range(16))
    an = sum(int(getattr(r, f'an{i}')) << i for i in range(4))
    seg = sum(int(getattr(r, name)) << i for i, name in enumerate(('ca','cb','cc','cd','ce','cf','cg','dp')))
    print(position, counter, direction, digit, scan, mask, controls, led, an, seg,
          int(regs['segment_position']), int(regs['counter']), int(regs['direction_right']),
          int(regs['scan_digit']), int(regs['scan_counter']))


p.sim_reset()
tick(0, 0)
regs = next(iter(p._sim_reg_state.values()))
# Every segment, every digit, independent switch inversion including each bit.
for position in range(32):
    for digit in range(4):
        for mask in (0, 65535, 0xa55a, 1 << (position // 2)):
            vector(position, 0, 1, digit, 0, mask, 0)
# All command combinations: precedence, thresholds, wraps, scan and pause.
for controls in range(32):
    period = 20_000_000 if controls & 8 else 5_000_000 if controls & 4 else 10_000_000
    for position in (0, 15, 16, 31):
        for counter in (0, period-2, period-1, 19_999_999):
            for direction in (0, 1):
                vector(position, counter, direction, 3, 24_999, 0x5aa5, controls)
# Native authoritative button: observe the current registered state before
# each edge. Two independently sampled synchronization stages precede debounce.
p.sim_reset()
button = make_button()
assert tuple(map(int, p.sim_call(button, p.uint1_t(1)))) == (0, 0, 0, 0)
b = next(iter(p._sim_reg_state.values()))
assert (int(b['sync_meta']), int(b['sync_value']), int(b['count'])) == (1, 0, 0)
assert not int(p.sim_call(button, p.uint1_t(1)).level)
assert (int(b['sync_meta']), int(b['sync_value']), int(b['count'])) == (1, 1, 0)
b['count'] = 1_999_998
assert not int(p.sim_call(button, p.uint1_t(1)).level)
assert int(b['count']) == 1_999_999
assert not int(p.sim_call(button, p.uint1_t(1)).level)
assert tuple(map(int, p.sim_call(button, p.uint1_t(1)))) == (1, 1, 0, 1)
assert tuple(map(int, p.sim_call(button, p.uint1_t(0)))) == (1, 0, 0, 0)
assert tuple(map(int, p.sim_call(button, p.uint1_t(0)))) == (1, 0, 0, 0)
b['count'] = 1_999_999
assert int(p.sim_call(button, p.uint1_t(0)).level)
assert tuple(map(int, p.sim_call(button, p.uint1_t(0)))) == (0, 0, 1, 0)
