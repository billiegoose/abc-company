"""Replay the bounded successor frontier for production scene admission."""
from dataclasses import dataclass
import heapq

from scripts.analyze_endpoint_banks import Endpoint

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
