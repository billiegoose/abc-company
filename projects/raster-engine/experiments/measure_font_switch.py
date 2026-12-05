#!/usr/bin/env python3
"""Measure a drained bank/config switch using the unmodified native RFV2 reader.

This is a software experiment, not a new hardware implementation or a row
admission proof. Run with the repository's prepared Pypeline environment.
"""
from itertools import product
from pathlib import Path
import random
import sys

RASTER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RASTER))

import pypeline as p
from fpga.font_v2 import SCENE_FONTS, load_font
from fpga.demand_font36_image import pack_font
from fpga.demand_font36 import packed_probe_config
from hardware.font_v2.packed_renderer import packed_request_t, read_queued_glyph_row


def measure(fonts, first, second, *, drain, stall=False, text='AVATAR', row=13):
    """Compare complete glyph outputs with the independent RFV2 decoder."""
    p.sim_reset()
    packed = [pack_font(f) for f in fonts]
    configs = [packed_probe_config(f) for f in packed]
    words = [f.words + (0,) * (1024 - len(f.words)) for f in packed]
    points = list(map(ord, text * 2))
    count = len(text)
    requests = [packed_request_t(first=i*count, end=(i+1)*count, y=row,
                                 origin=7+93*i, span=i) for i in range(2)]
    expected = []
    for i, bank in enumerate((first, second)):
        f = fonts[bank]
        history = []
        for j in range(i*count, (i+1)*count):
            glyph = f.mapping.get(points[j], 0)
            origin = max((x+f.advance(previous, glyph, f.spacing)
                          for previous, x in history[-2:]), default=7+93*i)
            history.append((glyph, origin))
            expected.append((i, j, origin, f.rows[glyph][row],
                             (f.metadata[glyph] >> 26) & 31, int(j == (i+1)*count-1)))
    if not drain and first != second:
        raise ValueError('overlapping different fonts requires per-stage font tags')
    sent = 0
    a = b = cp = 0
    bank = first
    retired = False
    samples, clocks, accepted = [], [], []
    rng = random.Random(73)
    for cycle in range(1000):
        if retired and drain:
            bank = second
        offer = sent == 0 or (sent == 1 and (retired or not drain))
        take = int(not stall or rng.randrange(4) != 0)
        out = p.sim_call(read_queued_glyph_row, configs[bank], cp, a, b,
                         requests[min(sent, 1)], int(offer), 0, take)
        if offer and out.request_ready:
            accepted.append(cycle)
            sent += 1
        address = int(out.text_address)
        cp = points[address] if address < len(points) else 0
        if out.enable:
            a = words[bank][int(out.font_address_a)]
            b = words[bank][int(out.font_address_b)]
        if out.valid and take:
            r = out.row
            samples.append(tuple(map(int, (out.span, r.index, r.origin, r.bits, r.width, out.last))))
            clocks.append(cycle)
            if out.last and out.span == 0:
                retired = True
        if len(samples) == len(expected):
            break
    assert samples == expected, (first, second, drain, stall, text, row, samples, expected)
    assert sent == 2
    return accepted, clocks, clocks[count]-clocks[count-1]


def main():
    names = SCENE_FONTS
    fonts = [load_font(RASTER/'fonts'/name) for name in names]
    cases = 0
    for first, second in product(range(len(fonts)), repeat=2):
        if first == second:
            accepted, clocks, gap = measure(fonts, first, second, drain=False)
            assert gap == 3
            print(names[first], 'continuous:', accepted, clocks, 'gap', gap)
            cases += 1
        accepted, clocks, gap = measure(fonts, first, second, drain=True)
        assert gap == 18
        print(names[first], '->', names[second], 'drained:', accepted, clocks, 'gap', gap)
        cases += 1
        for text, row in (('A', 0), ('AVATAR', 13), ('A─€🙂W', 20), ('W', 31)):
            for stall in (False, True):
                _, _, gap = measure(fonts, first, second, drain=True, stall=stall, text=text, row=row)
                if not stall:
                    assert gap == 18, (first, second, text, row, gap)
                cases += 1
    print(f'{cases} exact native reader cases passed')


if __name__ == '__main__':
    main()
