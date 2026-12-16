"""Compile the fixed-radius ROM fixture and certify its frontier storage."""
from dataclasses import dataclass

from compiler.engine import _expand_radii, normalize_rect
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
    profiles = {}
    for ident, raw in enumerate(scene.get('shapes', ())):
        radii = _expand_radii(raw.get('radius', 0))
        if any(radii):
            if radii != [RADIUS] * 4:
                raise ValueError(f'Fixed-radius demand capture supports uniform radius {RADIUS}')
            r = normalize_rect(dict(raw, id=ident))
            if (r['radii'] != radii or r['x'] < 0 or r['y'] < 0 or
                    r['x'] + r['w'] > WIDTH or r['y'] + r['h'] > HEIGHT):
                raise ValueError('Rounded rectangles must fit inside the viewport and be at least 16 × 16')
            profiles[ident] = (1, 1)
    image, entrants, peak, _ = compile_ordered_scene(
        scene, font, profiles, MAX_LEFT_STEP, PENDING_CAPACITY)
    return image, entrants, peak


def compile_ordered_scene(scene, font, profiles, left_step, capacity, advance_x=None):
    """Compile entrants and replay each immutable successor through the frontier."""
    if scene.get('paletteEvents'):
        raise ValueError('Endpoint-bank demand capture requires a fixed palette')
    image = compile_scene(scene, font)
    reference = RoundedPixelReference(scene, font)
    identities = [f'rect:{r["id"]}' for r in reference.rects]
    identities.extend(f'text:{i}' for i in range(len(reference.texts)))
    if len(identities) > 256:
        raise ValueError('Endpoint identities exceed the nine-bit bank field')
    ids = {f'{identity}:{side}': 2*i + end for i, identity in enumerate(identities)
           for end, side in enumerate(('start', 'stop'))}
    entrants, previous, peak, max_steps = [], (), 0, 0
    for row in range(HEIGHT):
        old = {edge.key: edge for edge in previous}
        candidates, entering = {}, []
        for edge in reference.endpoints(row):
            word = edge.packed
            if edge.op == 'PAINT' and edge.shape in profiles:
                left, right = profiles[edge.shape]
                # The source field identifies a TEXT descriptor only for text.
                # A solid can carry its profile pair without widening the bank.
                word |= (left if edge.delta == 1 else right) << 19
            key = ((edge.x << 45) | (((word >> 17) & 1) << 44) |
                   ((word >> 18) << 15) | (edge.layer << 9) | ids[edge.key])
            candidates[edge.key] = _KeyedEdge(edge.x, edge.key, key)
            if edge.key in old:
                if advance_x is not None and advance_x(old[edge.key].order, row) != edge.x:
                    raise AssertionError(f'Successor motion disagrees for {edge.key} on row {row}')
            else:
                if row != edge.top:
                    raise ValueError(f'Endpoint reappears inside its lifetime on row {row}')
                entering.append(key)
        ordered = []
        steps = 0
        for step in frontier_cycles(previous, candidates, left_step=left_step):
            steps += 1
            peak = max(peak, step.pending)
            if step.pending > capacity:
                raise ValueError(f'Endpoint successor exceeds {capacity} pending edges on row {row}')
            if step.written is not None:
                ordered.append(step.written)
        if ordered != sorted(candidates.values(), key=lambda edge: edge.order):
            raise AssertionError(f'Endpoint frontier order failed on row {row}')
        max_steps = max(max_steps, steps)
        previous = tuple(ordered)
        entrants.extend(sorted(entering))
    if len(entrants) > 512:
        raise ValueError('Endpoint entrant ROM exceeds 512 records')
    return image, tuple(entrants), peak, max_steps
