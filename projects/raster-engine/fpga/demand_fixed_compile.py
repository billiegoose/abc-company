"""Compile the fixed-radius ROM fixture and certify its frontier storage."""
from dataclasses import dataclass

from engine import _expand_radii, normalize_rect
from fpga.demand_compile import WIDTH, HEIGHT, compile_scene
from fpga.demand_fixed_profile import MAX_LEFT_STEP, PENDING_CAPACITY, RADIUS
from scripts.analyze_endpoint_frontier import frontier_cycles
from scripts.rounded_pixel_reference import RoundedPixelReference


@dataclass(frozen=True)
class _KeyedEdge:
    x: int
    key: str
    order: int


def compile_fixed_scene(scene, font):
    """Return the RD03 assets, one resolved key per entering edge, and peak occupancy."""
    if scene.get('paletteEvents'):
        raise ValueError('Fixed-radius demand capture requires a fixed palette')
    rounded = set()
    for ident, raw in enumerate(scene.get('shapes', ())):
        radii = _expand_radii(raw.get('radius', 0))
        if any(radii):
            if radii != [RADIUS] * 4:
                raise ValueError(f'Fixed-radius demand capture supports uniform radius {RADIUS}')
            r = normalize_rect(dict(raw, id=ident))
            if (r['radii'] != radii or r['x'] < 0 or r['y'] < 0 or
                    r['x'] + r['w'] > WIDTH or r['y'] + r['h'] > HEIGHT):
                raise ValueError('Rounded rectangles must fit inside the viewport and be at least 16 × 16')
            rounded.add(ident)

    image = compile_scene(scene, font)
    reference = RoundedPixelReference(scene, font)
    identities = [f'rect:{r["id"]}' for r in reference.rects]
    identities.extend(f'text:{i}' for i in range(len(reference.texts)))
    ids = {f'{identity}:{side}': 2*i + end for i, identity in enumerate(identities)
           for end, side in enumerate(('start', 'stop'))}
    entrants, previous, peak = [], (), 0
    for row in range(HEIGHT):
        old_ids = {edge.key for edge in previous}
        candidates, entering = {}, []
        for edge in reference.endpoints(row):
            word = edge.packed
            if edge.op == 'PAINT' and edge.shape in rounded:
                word |= 1 << 19  # Spare source bit on solid edges in the internal bank.
            key = ((edge.x << 45) | (((word >> 17) & 1) << 44) |
                   ((word >> 18) << 15) | (edge.layer << 9) | ids[edge.key])
            candidates[edge.key] = _KeyedEdge(edge.x, edge.key, key)
            if edge.key not in old_ids:
                if row != edge.top:
                    raise ValueError(f'Endpoint reappears inside its lifetime on row {row}')
                entering.append(key)
        ordered = []
        for step in frontier_cycles(previous, candidates, left_step=MAX_LEFT_STEP):
            peak = max(peak, step.pending)
            if step.pending > PENDING_CAPACITY:
                raise ValueError(f'Fixed-radius successor exceeds {PENDING_CAPACITY} pending edges on row {row}')
            if step.written is not None:
                ordered.append(step.written)
        if ordered != sorted(candidates.values(), key=lambda edge: edge.order):
            raise AssertionError(f'Fixed-radius frontier order failed on row {row}')
        previous = tuple(ordered)
        entrants.extend(sorted(entering))
    return image, tuple(entrants), peak
