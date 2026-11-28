"""Replay an A/B row successor using the circular-corner movement bound."""
from dataclasses import dataclass
import argparse
import heapq
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.analyze_endpoint_banks import (
    Endpoint, EndpointBanks, reference_endpoints, solid_specs, stress_scenes,
)
from scripts.analyze_x_programs import compile_scene

MAX_RADIUS = 512
MAX_LEFT_STEP = 17
END_OF_ROW = 2048


@dataclass(frozen=True)
class FrontierCycle:
    floor: int
    arriving: Endpoint | None
    entrant: Endpoint | None
    written: Endpoint | None
    take_entrant: bool
    pending: int


def frontier_cycles(previous, candidates, *, left_step=MAX_LEFT_STEP):
    """Scan A and write B at most once each cycle, with an independent entrant head."""
    old_ids = {edge.key for edge in previous}
    entrants = iter(sorted((edge for key, edge in candidates.items() if key not in old_ids),
                           key=lambda edge: edge.order))
    source = iter(previous)
    entrant = next(entrants, None)
    old = next(source, None)
    pending = []
    while old is not None or entrant is not None or pending:
        arriving = candidates.get(old.key) if old is not None else None
        floor = max(0, old.x - left_step) if old is not None else END_OF_ROW
        if arriving is not None and arriving.x < floor:
            raise AssertionError('endpoint moved farther left than its admission bound')
        take_entrant = (entrant is not None and entrant.x < floor
                        and (not pending or entrant.order < pending[0][0]))
        written = None
        if take_entrant:
            written = entrant
        elif pending and pending[0][1].x < floor:
            _, written = heapq.heappop(pending)
        if arriving is not None:
            heapq.heappush(pending, (arriving.order, arriving))
        yield FrontierCycle(floor, arriving, entrant, written, take_entrant, len(pending))
        if take_entrant:
            entrant = next(entrants, None)
        old = next(source, None)


def measure(scene, capacity):
    """Check every publish against the reference and certify pending storage."""
    if any(max(rect['radii']) > MAX_RADIUS for rect in solid_specs(scene)):
        raise ValueError(f'frontier prototype supports normalized radii through {MAX_RADIUS}')
    model = EndpointBanks(scene)
    banks = [(), ()]
    front = 0
    peak_pending = peak_cycles = startup_cycles = concurrent_writes = 0
    first_capacity_failure = None
    for row in range(model.height):
        previous = banks[front]
        candidates = {}
        for geom in model.geometries:
            if not geom.y <= row < geom.y + geom.h:
                continue
            pair, _ = geom.endpoints(row, model.width, model.height, model.profiles)
            candidates.update((edge.key, edge) for edge in pair)
        destination = []
        consumer = []
        cycles = 0
        for index, step in enumerate(frontier_cycles(previous, candidates)):
            # The compositor's independent read port sees A's original data.
            if index < len(previous):
                consumer.append(banks[front][index])
                concurrent_writes += int(step.written is not None)
            if step.written is not None:
                destination.append(step.written)
            peak_pending = max(peak_pending, step.pending)
            if step.pending > capacity and first_capacity_failure is None:
                first_capacity_failure = row
            cycles += 1
        assert tuple(consumer) == previous
        successor = tuple(destination)
        expected = reference_endpoints(model.rects, model.text_edges, row, model.width, model.height)
        if successor != expected:
            raise AssertionError(f'endpoint parity failed at row {row}')
        banks[1 - front] = successor
        front = 1 - front
        if row == 0:
            startup_cycles = cycles
        else:
            peak_cycles = max(peak_cycles, cycles)

    return dict(rows=model.height, peak_pending=peak_pending, startup_cycles=startup_cycles,
                peak_cycles=peak_cycles, concurrent_writes=concurrent_writes,
                first_capacity_failure=first_capacity_failure)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scene', action='append', type=Path)
    parser.add_argument('--capacity', type=int, default=16)
    args = parser.parse_args()
    if args.capacity < 1:
        parser.error('--capacity must be positive')
    names = ('amber-os', 'amber-components', 'paint')
    paths = args.scene or [ROOT / 'scenes' / (name + '.json') for name in names]
    cases = [(path.stem, compile_scene(path)) for path in paths]
    if args.scene is None:
        cases.extend(stress_scenes())
    for name, scene in cases:
        stats = measure(scene, args.capacity)
        failed = stats['first_capacity_failure']
        admission = 'fits' if failed is None else f'exceeds capacity on row {failed}'
        print(f"{name}: {stats['rows']} rows, pending peak {stats['peak_pending']}, "
              f"startup {stats['startup_cycles']} clocks, steady peak {stats['peak_cycles']} clocks, "
              f"{stats['concurrent_writes']} concurrent writes, {admission}")


if __name__ == '__main__':
    main()
