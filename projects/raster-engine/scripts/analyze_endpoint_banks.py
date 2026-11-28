"""Experimental immutable scanline endpoint banks and curve preparation.

Run from any directory: python3 scripts/analyze_endpoint_banks.py
The renderer is an oracle, not the source of the successor endpoint stream.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
import hashlib
import heapq
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import canvas_size, circle_insets, normalize_rect, _span_for_rect, initial_palette
from fpga.demand import Program
from fpga.demand_compile import (prepare_visual_text, pack_edge, unpack_edge, unpack_text,
                                 MAX_NODES, MAX_TEXTS, MAX_CODEPOINTS)
from fpga.font_v2 import load_font
from scripts.analyze_x_programs import compile_scene, distribution, timing_metrics

WINDOWS = (1, 2, 4, 8, 16, 32, 64)


@dataclass(frozen=True)
class Endpoint:
    x: int
    layer: int
    delta: int
    key: str
    shape: int
    op: str = 'PAINT'
    top: int = 0
    bottom: int = 0

    @property
    def packed(self):
        return pack_edge(self.x, self.layer, self.delta == 1, self.op == 'TEXT',
                         self.shape if self.op == 'TEXT' else 0, self.top, self.bottom)

    @property
    def order(self):
        # RD03 orders coincident endpoints STOP before START, then by packed word.
        # Geometry identity breaks otherwise identical solid records.
        return self.x, self.delta, self.packed, self.key

    def snapshot(self):
        result = dict(key=self.key, x=self.x, layer=self.layer,
                      delta=self.delta, shape=self.shape, top=self.top, bottom=self.bottom)
        if self.op == 'TEXT':
            result.update(op='TEXT', source=self.shape)
        return result


def generate_profile(radius):
    """Incremental circle recurrence; count horizontal adjustment iterations."""
    if radius < 0:
        raise ValueError('negative radius')
    inset = radius
    x, y, error = 1, 2*radius-1, 2-4*radius
    values, steps = [], 0
    for _ in range(radius):
        while inset and error <= 0:
            inset -= 1
            error += 4*x+4
            x += 2
            steps += 1
        values.append(inset)
        error += 4-4*y
        y -= 2
    return tuple(values), steps


@dataclass(frozen=True)
class Profiles:
    directory: tuple
    words: tuple
    horizontal_steps: int

    @classmethod
    def prepare(cls, radii):
        directory, words, steps = [], [], 0
        for radius in sorted(set(radii)-{0}):
            profile, adjustments = generate_profile(radius)
            if profile != tuple(circle_insets(radius)):
                raise AssertionError('curve differs from renderer')
            directory.append((radius, len(words)))
            words.extend(profile)
            steps += adjustments
        return cls(tuple(directory), tuple(words), steps)

    def lookup(self, radius, row):
        # Directory resolution would occur at scene preparation, not per pixel.
        if not 0 <= row < radius:
            raise ValueError('profile row out of range')
        return self.words[dict(self.directory)[radius]+row]

    def metrics(self, requests):
        entries = len(self.words)
        bits = max(1, max(self.words, default=0).bit_length())
        return dict(radius_requests=requests, unique_radii=[r for r, _ in self.directory],
                    directory=[dict(radius=r, address=a) for r, a in self.directory],
                    entries=entries, horizontal_steps=self.horizontal_steps,
                    minimum_entry_bits=bits, payload_bytes_8bit=entries if bits <= 8 else None,
                    payload_bytes_16bit=2*entries, unshared_entries=None,
                    estimated_generation_clocks=4*entries+3*self.horizontal_steps+4*len(self.directory))


@dataclass(frozen=True)
class Geometry:
    identity: tuple
    x: int
    y: int
    w: int
    h: int
    layer: int
    radii: tuple = (0, 0, 0, 0)

    def endpoints(self, row, width, height, profiles):
        local = row-self.y
        tl, tr, br, bl = self.radii
        left = profiles.lookup(tl, local) if local < tl else (
            profiles.lookup(bl, self.h-1-local) if local >= self.h-bl else 0)
        right = profiles.lookup(tr, local) if local < tr else (
            profiles.lookup(br, self.h-1-local) if local >= self.h-br else 0)
        reads = int(local < tl or local >= self.h-bl)+int(local < tr or local >= self.h-br)
        a = max(0, min(width, self.x+left))
        b = max(0, min(width, self.x+self.w-right))
        if a >= b:
            return (), reads
        kind, ident = self.identity
        op = 'TEXT' if kind == 'text' else 'PAINT'
        top, bottom = max(0, self.y), min(height, self.y+self.h)
        return (Endpoint(a, self.layer, 1, f'{kind}:{ident}:start', ident, op, top, bottom),
                Endpoint(b, self.layer, -1, f'{kind}:{ident}:stop', ident, op, top, bottom)), reads


def solid_specs(scene):
    """Normalize geometry but retain unclipped origins for correct corner traversal."""
    width, height = canvas_size(scene)
    for ident, raw in enumerate(scene.get('shapes', [])):
        rect = normalize_rect(dict(raw, id=ident))
        if (rect['w'] > 0 and rect['h'] > 0 and rect['x'] < width
                and rect['x']+rect['w'] > 0 and rect['y'] < height
                and rect['y']+rect['h'] > 0):
            yield rect


def visual_text(scene, font=None):
    width, height = canvas_size(scene)
    # Text source priority is layer, then original text order. Solid records
    # do not participate in source numbering or text snapshot deduplication.
    program = Program(dict(scene, width=width, height=height, shapes=[]))
    return prepare_visual_text(program, load_font() if font is None else font)


def reference_endpoints(rects, text_edges, row, width, height):
    """Full independent row evaluation: direct circle spans + RD03 lifetime filter.

    No previous-bank state, profile cache or successor sorter is involved.
    Text edges are read directly from the production compiler's packed output.
    """
    result = []
    for rect in rects:
        span = _span_for_rect(rect, row)
        if span is None:
            continue
        left, right = (max(0, min(width, x)) for x in span)
        if left >= right:
            continue
        ident = rect['id']
        top, bottom = max(0, rect['y']), min(height, rect['y']+rect['h'])
        for x, delta, name in ((left, 1, 'start'), (right, -1, 'stop')):
            result.append(Endpoint(x, rect['layer'], delta, f'rect:{ident}:{name}',
                                   ident, 'PAINT', top, bottom))
    for word in text_edges:
        e = unpack_edge(word)
        if e['top'] <= row < e['bottom']:
            source = e['source']
            name = 'start' if e['start'] else 'stop'
            result.append(Endpoint(e['x'], e['layer'], 1 if e['start'] else -1,
                                   f'text:{source}:{name}', source, 'TEXT', e['top'], e['bottom']))
    return tuple(sorted(result, key=lambda e: e.order))


def inversion_count(ranks):
    """Fenwick tree, O(n log n), independent of the bounded sorter."""
    tree = [0]*(len(ranks)+1)
    total = 0
    for i, rank in enumerate(ranks):
        p = rank+1
        prefix = 0
        while p:
            prefix += tree[p]
            p -= p & -p
        total += i-prefix
        p = rank+1
        while p < len(tree):
            tree[p] += 1
            p += p & -p
    return total


def required_window(stream):
    """Minimum min-selection window, including incoming record (1 = passthrough)."""
    target = sorted(stream, key=lambda e: e.order)
    ranks = {e.key: i for i, e in enumerate(target)}
    displacement = [i-ranks[e.key] for i, e in enumerate(stream)]
    return (1+max(displacement) if displacement else 0,
            max(map(abs, displacement), default=0),
            inversion_count([ranks[e.key] for e in stream]))


def window_sort(stream, capacity):
    """Fixed lookahead; return None on a frontier violation, never publish partial output."""
    if capacity < 1:
        raise ValueError('window capacity must be positive')
    pending, output = [], []
    for edge in stream:
        heapq.heappush(pending, (edge.order, edge))
        if len(pending) == capacity:
            _, item = heapq.heappop(pending)
            if output and item.order < output[-1].order:
                return None
            output.append(item)
    while pending:
        _, item = heapq.heappop(pending)
        if output and item.order < output[-1].order:
            return None
        output.append(item)
    return tuple(output)


def merge(left, right):
    """Linear immutable merge of two ordered endpoint streams."""
    return tuple(heapq.merge(left, right, key=lambda e: e.order))


def merge_sort(stream):
    """Exact fallback with explicit sequential merge-pass traffic model."""
    runs = [(e,) for e in stream]
    transfers = 0
    while len(runs) > 1:
        next_runs = []
        for i in range(0, len(runs), 2):
            left = runs[i]
            right = runs[i+1] if i+1 < len(runs) else ()
            next_runs.append(merge(left, right))
            transfers += len(left)+len(right)
        runs = next_runs
    return (runs[0] if runs else ()), transfers


class EndpointBanks:
    """Two immutable published banks; preparation reads only the previous bank."""
    def __init__(self, scene, capacity=8, font=None):
        if capacity < 1:
            raise ValueError('window capacity must be positive')
        self.width, self.height = canvas_size(scene)
        self.capacity = capacity
        self.banks = [(), ()]
        self.published = 0
        self.y = -1
        self.events = defaultdict(list)
        self.active = {}
        radii = []
        self.rects = tuple(solid_specs(scene))
        self.texts, self.codepoints, self.text_edges = visual_text(scene, font)
        self.descriptors = tuple(unpack_text(word) for word in self.texts)
        self.geometries = []
        for raw in self.rects:
            geom = Geometry(('rect', raw['id']), raw['x'], raw['y'], raw['w'], raw['h'],
                            raw['layer'], tuple(raw['radii']))
            self.geometries.append(geom)
            radii.extend(r for r in geom.radii if r)
        # Each line is a separate RD03 source. Retain its signed text origin
        # and Unicode range in the descriptor table, not in the endpoint bank.
        bottoms = {e['source']: e['bottom'] for e in map(unpack_edge, self.text_edges)}
        for source, d in enumerate(self.descriptors):
            self.geometries.append(Geometry(('text', source), d['left'], d['top'],
                                            d['width'], bottoms[source]-d['top'], d['layer']))
        for geom in self.geometries:
            self.events[max(0, geom.y)].append((True, geom))
            self.events[min(self.height, geom.y+geom.h)].append((False, geom))
        self.profiles = Profiles.prepare(radii)
        self.profile_metrics = self.profiles.metrics(len(radii))
        self.profile_metrics['unshared_entries'] = sum(radii)

    @property
    def current(self):
        return self.banks[self.published]

    def advance(self):
        y = self.y+1
        if y >= self.height:
            raise ValueError('end of frame')
        events = self.events[y]
        for start, geom in events:
            if start:
                if geom.identity in self.active:
                    raise ValueError('duplicate geometry identity')
                self.active[geom.identity] = geom
            else:
                del self.active[geom.identity]
        # Evaluate descriptors, including temporarily clipped/empty objects so
        # that their endpoints can reappear. This is a separately costed pass.
        candidates, reads = {}, 0
        for geom in self.active.values():
            pair, n = geom.endpoints(y, self.width, self.height, self.profiles)
            reads += n
            for edge in pair:
                if edge.key in candidates:
                    raise ValueError('duplicate endpoint key')
                candidates[edge.key] = edge
        previous = self.current
        old = {e.key: e for e in previous}
        surviving = tuple(candidates[e.key] for e in previous if e.key in candidates)
        entering = tuple(e for k, e in candidates.items() if k not in old)
        required, rank_shift, inversions = required_window(surviving)
        ordered = window_sort(surviving, self.capacity)
        fallback = ordered is None
        fallback_transfers = 0
        if fallback:
            ordered, fallback_transfers = merge_sort(surviving)
        new_sorted, insertion_transfers = merge_sort(entering)
        successor = merge(ordered, new_sorted)
        if len(successor) != len(candidates):
            raise AssertionError('lost endpoint')
        # Only now may the consumer see the new bank. The previous tuple was
        # never changed, including when the bounded window failed.
        destination = 1-self.published
        self.banks[destination] = successor
        self.published = destination
        self.y = y
        moves = [e.x-old[e.key].x for e in surviving]
        n, p = len(successor), len(previous)
        # Explicit estimates, not hardware latency. A conservative serial
        # schedule: event/descriptor pass, source scan, sorter stream, merge,
        # destination write. Full-rate merge passes assume separate scratch
        # read/write ports and a register-window min selector.
        fixed = (8+2*len(events)+2*len(self.active)+reads+p+n+len(surviving)+n
                 +insertion_transfers)
        metrics = dict(y=y, endpoints=n, previous_endpoints=p, active_objects=len(self.active),
                       active_visual_lines=sum(g.identity[0] == 'text' for g in self.active.values()),
                       text_endpoints=sum(e.op == 'TEXT' for e in successor),
                       entered=len(entering), removed=p-len(surviving),
                       moved=sum(d != 0 for d in moves), max_pixel_displacement=max(map(abs, moves), default=0),
                       max_leftward_displacement=max(0, max((-d for d in moves), default=0)),
                       max_rank_displacement=rank_shift, inversions=inversions,
                       required_window=required, curve_reads=reads, lifetime_events=len(events),
                       entry_sort_transfers=insertion_transfers, fallback=int(fallback),
                       fallback_sort_transfers=fallback_transfers, ideal_copy_clocks=max(p,n),
                       estimated_serial_clocks=fixed+(len(surviving)+fallback_transfers if fallback else 0),
                       fixed_serial_clocks=fixed,
                       survivor_sort_transfers=(len(surviving)*((len(surviving)-1).bit_length()) if surviving else 0),
                       surviving=len(surviving))
        return successor, metrics


def analyze(scene, capacity=8, font=None):
    model = EndpointBanks(scene, capacity, font)
    rows = []
    digest = hashlib.sha256()
    for y in range(model.height):
        edges, stats = model.advance()
        reference = reference_endpoints(model.rects, model.text_edges, y, model.width, model.height)
        if edges != reference:
            raise AssertionError(f'endpoint mismatch at row {y}')
        digest.update(json.dumps([e.snapshot() for e in edges], sort_keys=True).encode())
        rows.append(stats)
    metrics = {k: distribution([r[k] for r in rows]) for k in rows[0] if k != 'y'}
    windows = {}
    for window in WINDOWS:
        failures = [r for r in rows if r['required_window'] > window]
        costs = [r['fixed_serial_clocks']+(r['surviving']+r['survivor_sort_transfers']
                 if r['required_window'] > window else 0) for r in rows]
        windows[str(window)] = dict(fallback_rows=len(failures), max_serial_clocks=max(costs))
    timing = {}
    for mode in ('720p60', '1080p60'):
        t = timing_metrics(mode)
        timing[mode] = {}
        for hz in (100_000_000, 148_500_000):
            budget = t['clocks_per_line']*hz//t['pixel_hz']
            blank = t['vblank_clocks']*hz//t['pixel_hz']
            timing[mode][str(hz)] = dict(line_budget=budget, vblank_budget=blank,
                rows_over_budget=sum(r['estimated_serial_clocks'] > budget for r in rows),
                nonzero_rows_over_budget=sum(r['estimated_serial_clocks'] > budget for r in rows[1:]),
                peak_line_fraction=metrics['estimated_serial_clocks']['max']/budget,
                profile_generation_fraction=model.profile_metrics['estimated_generation_clocks']/blank,
                profile_plus_row_zero_clocks=model.profile_metrics['estimated_generation_clocks']+rows[0]['estimated_serial_clocks'],
                profile_plus_row_zero_fraction=(model.profile_metrics['estimated_generation_clocks']+rows[0]['estimated_serial_clocks'])/blank)
    peak = metrics['endpoints']['max']
    return dict(width=model.width, height=model.height, rectangles=len(scene.get('shapes', [])),
                texts=len(scene.get('texts', [])), visual_text_lines=len(model.texts),
                codepoints=len(model.codepoints), scene_records=len(model.geometries),
                rd03_limits=dict(nodes=MAX_NODES, texts=MAX_TEXTS, codepoints=MAX_CODEPOINTS),
                exceeds_rd03_scene_records=len(model.geometries)>MAX_NODES,
                verified_rows=len(rows), endpoint_sha256=digest.hexdigest(),
                profiles=model.profile_metrics, metrics=metrics, windows=windows, timing=timing,
                peak_bank_payload_bytes_32bit=2*peak*4,
                exceeds_510_active_endpoints=peak>510, rows=rows)


def stress_scenes():
    def scene(shapes, width=1920, height=1080):
        return dict(width=width, height=height, palette=initial_palette(), shapes=shapes)
    def rect(i, x, y, w, h, r=0):
        return dict(id=i, x=x, y=y, w=w, h=h, radius=r, layer=1+i%63)
    yield 'moving-rounded-edges', scene([rect(i, i*7, i%64, 256, 256, 128) for i in range(128)])
    yield 'dense-crossing', scene([rect(i, 300+i, 0, 1024, 1024, 512) for i in range(128)]+[
        rect(128+i, 700+i, 0, 1, 1080) for i in range(127)])
    yield 'row-replacement', scene([rect(i, i*3, 0, 2, 1) for i in range(127)]+[
        rect(127+i, 1000-i*3, 1, 2, 1) for i in range(128)])
    yield 'clipped-reappearance', scene([rect(0, -15, 0, 20, 40, [0,20,20,0]),
                                         rect(1, 27, 0, 20, 40, [20,0,0,20])], 32, 40)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scene', type=Path, action='append')
    parser.add_argument('--window', type=int, default=8)
    parser.add_argument('--out-dir', type=Path, default=ROOT/'analysis/endpoint-banks')
    parser.add_argument('--skip-stress', action='store_true')
    args = parser.parse_args()
    if args.window < 1:
        parser.error('--window must be positive')
    paths = args.scene or [ROOT/'scenes'/f'{name}.json' for name in ('amber-os','amber-components','paint')]
    args.out_dir.mkdir(parents=True, exist_ok=True)
    report = dict(window=args.window, assumptions='RD03 visual-line descriptors, source indices and Unicode snapshots from shared production preparation; rounded solids. '
                  'Exact ordered endpoint identity checked against direct circle-span and packed RD03 lifetime reference. Cycle estimates assume one clock per '
                  'streamed endpoint/merge-pass transfer, two per descriptor/event, one per curve read, eight setup. '
                  'Fallback charges a full failed survivor pass plus exact merge passes. Scratch, directory, descriptors, '
                  'compositor, text, contention, routing and synthesis are not included in bank bytes or timing.', scenes={})
    cases = [(p.stem, compile_scene(p), hashlib.sha256(p.read_bytes()).hexdigest()) for p in paths]
    if not args.skip_stress:
        cases.extend((name, scene, None) for name, scene in stress_scenes())
    for name, scene, source_hash in cases:
        result = analyze(scene, args.window)
        rows = result.pop('rows')
        (args.out_dir/f'{name}-rows.json').write_text(json.dumps(rows, separators=(',', ':'))+'\n')
        result['source_sha256'] = source_hash
        report['scenes'][name] = result
        m = result['metrics']
        print(f'{name}: {result["verified_rows"]} rows, endpoints={m["endpoints"]["max"]}, '
              f'movement={m["max_pixel_displacement"]["max"]}, inversions={m["inversions"]["max"]}, '
              f'window={m["required_window"]["max"]}, fallback={m["fallback"]["total"]}, '
              f'curve words={result["profiles"]["entries"]}, cycles={m["estimated_serial_clocks"]["max"]}')
    (args.out_dir/'metrics.json').write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    main()
