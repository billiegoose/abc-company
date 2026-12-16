"""Prepare the immutable, per-corner deltas used by the endpoint successor."""
from dataclasses import dataclass

from compiler.engine import circle_insets
from fpga.demand_compile import HEIGHT, WIDTH, DemandImage
from fpga.demand_curve_layout import RDC1_CURVES
from fpga.demand_fixed_compile import compile_ordered_scene
from scripts.analyze_endpoint_banks import solid_specs


@dataclass(frozen=True)
class CurveScene:
    image: DemandImage
    entrants: tuple[int, ...]
    deltas: tuple[int, ...]
    radii: tuple[int, ...]
    pair_count: int
    max_left_step: int
    peak_pending: int
    max_steps: int

    @property
    def geometry_clocks(self):
        # Accept, initialize, one seven-clock step per replay iteration, then
        # a final seven-clock step to detect drain and publish the bank.
        return 9 + 7*self.max_steps


def compile_curve_scene(scene, font, *, left_step=None, layout=RDC1_CURVES):
    """Preserve normalized corners and certify the selected successor layout."""
    span = layout.profile_span
    pairs = {(0, 0): 0}
    shape_pairs = {}
    for rect in solid_specs(scene):
        tl, tr, br, bl = rect['radii']
        if any((tl, tr, br, bl)):
            x, y, w, h = (rect[name] for name in ('x', 'y', 'w', 'h'))
            if x < 0 or y < 0 or x+w > WIDTH or y+h > HEIGHT:
                raise ValueError('Curved endpoint lifetimes must fit inside the viewport')
        for pair in ((tl, bl), (tr, br)):
            pairs.setdefault(pair, len(pairs))
        shape_pairs[rect['id']] = (pairs[tl, bl], pairs[tr, br])
    if len(pairs) > 16:
        raise ValueError('Curve ROM fits at most 16 top/bottom pairs including (0, 0)')
    radii = tuple(sorted({radius for pair in pairs for radius in pair if radius}))
    if radii and radii[-1] >= span:
        raise ValueError(f'Curve ROM supports radii through {span-1} pixels')
    supplied = scene.get('precomputedCurves')
    inputs = {}
    if supplied is not None:
        if not isinstance(supplied, dict) or supplied.get('version') != 1 or not isinstance(supplied.get('profiles'), list):
            raise ValueError('Invalid precomputed curve section')
        previous = 0
        for item in supplied['profiles']:
            radius, insets = item['radius'], item['insets']
            if (type(radius) is not int or not previous < radius <= 2047 or
                    not isinstance(insets, list) or len(insets) != radius or
                    any(type(n) is not int for n in insets) or insets != circle_insets(radius)):
                raise ValueError('Invalid or stale precomputed curve profile')
            inputs[radius] = insets
            previous = radius
        if not set(radii).issubset(inputs):
            raise ValueError('Precomputed curve section is missing a required radius')
    profiles = {0: [0]*span}
    for radius in radii:
        profile = inputs[radius] if supplied is not None else circle_insets(radius)
        profiles[radius] = profile + [0]*(span-radius)
    deltas = []
    for top, bottom in pairs:
        upper, lower = profiles[top], profiles[bottom]
        # Top shrinks moving down. Bottom grows moving down, which walks
        # the profile backward. Distance 0 at the top is handled by entry.
        deltas.extend((0, *(old-new for old, new in zip(upper, upper[1:]))))
        deltas.extend((*(new-old for new, old in zip(lower, lower[1:])), 0))
    movement = max(deltas)
    if movement >= 1 << layout.delta_bits:
        bits = {2: 'two', 4: 'four'}[layout.delta_bits]
        raise ValueError(f'Curve ROM deltas must fit in {bits} bits')
    if left_step is None:
        left_step = movement
    if not movement <= left_step <= layout.max_left_step:
        raise ValueError('Frontier movement bound does not cover the curve table')

    def advance_x(key, row):
        x = key >> 45
        if key & (1 << 15):  # TEXT
            return x
        base = ((key >> 16) & 15) * layout.pair_words
        above = row-((key >> 22) & 2047)
        below = ((key >> 33) & 2047)-1-row
        shrink = deltas[base+above] if above < span else 0
        grow = deltas[base+span+below] if below < span else 0
        return x+(grow-shrink if key & (1 << 44) else shrink-grow)

    image, entrants, peak, max_steps = compile_ordered_scene(
        scene, font, shape_pairs, left_step, layout.pending_capacity, advance_x)
    result = CurveScene(image, entrants, tuple(deltas), radii, len(pairs),
                        left_step, peak, max_steps)
    if result.geometry_clocks >= 1100:
        raise ValueError('Endpoint geometry exceeds the 74.25 MHz line budget')
    return result
