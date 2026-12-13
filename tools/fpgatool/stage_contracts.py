"""Immutable implementation and acceptance contracts shared by host and stages."""
from __future__ import annotations
from dataclasses import dataclass
import math
import re

OUTPUT = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]*\Z')
CHECKS = frozenset({'flash-pins', 'standard-pins', 'memory-pins', 'raster-run-lanes', 'raster-scene-lanes', 'raster-demand-lanes', 'entrant-wide-memory', 'entrant-split-memory', 'bram-transform-projection', 'bram-transform-retention'})

class RecipeError(ValueError):
    """An invalid or ambiguous recipe, never a reason to fall back."""


def fail(message):
    raise RecipeError(message)


def table(value, required, optional=()):
    if not isinstance(value, dict):
        fail('expected a table')
    unknown = value.keys() - set(required) - set(optional)
    missing = set(required) - value.keys()
    if unknown:
        fail(f'unknown fields: {", ".join(sorted(unknown))}')
    if missing:
        fail(f'missing fields: {", ".join(sorted(missing))}')
    return value


def string(value):
    if not isinstance(value, str) or not value.strip() or value != value.strip() or any(ord(c) < 32 for c in value):
        fail('expected a nonempty string without surrounding whitespace or control characters')
    return value


def choice(value, allowed):
    if string(value) not in allowed:
        fail(f'unsupported value {value!r}; expected one of {", ".join(sorted(allowed))}')
    return value


def boolean(value):
    if type(value) is not bool:
        fail('expected a boolean')
    return value


def integer(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        fail(f'expected integer in [{minimum}, {maximum}]')
    return value


def array(value, parse, *, nonempty=False):
    if not isinstance(value, list) or (nonempty and not value):
        fail('expected an array' + (' with at least one item' if nonempty else ''))
    return tuple(parse(item) for item in value)


def unique(items):
    if len(set(items)) != len(items):
        fail('duplicate array entries')
    return items


@dataclass(frozen=True)
class Implementation:
    synthesis: str
    bitstream: str
    seed: int | None
    transforms: tuple[str, ...]
    timing_model: str
    verify: str | None = None
    padding_names: tuple[str, ...] = ()
    padding_marked_names: tuple[str, ...] = ()
    padding_count: int | None = None
    buffer_parity: bool = False
    fixed_elaboration: bool = False
    timing_ripup: bool = False
    timing_weight: int | None = None


@dataclass(frozen=True)
class Acceptance:
    max_hold_violations: int
    require_device_id: bool
    clocks: tuple[tuple[str, float], ...]
    checks: tuple[str, ...]
    clock_free: bool


def parse_implementation(raw, backend):
    data = table(raw, ('synthesis', 'bitstream'), ('route', 'transforms', 'timing_model', 'verify', 'padding', 'buffer_parity', 'fixed_elaboration'))
    synthesis = choice(data['synthesis'], {'auto-pipelined', 'explicit-registers'})
    bitstream = string(data['bitstream'])
    if not OUTPUT.fullmatch(bitstream):
        fail('bitstream must be a filename stem, not a path')
    transforms = unique(array(data.get('transforms', []), lambda v: choice(v, {'pad-bram-data-lanes', 'normalize-xc7', 'buffer-bram-inputs'})))
    timing_model = choice(data.get('timing_model', 'pinned-default'), {'pinned-default', 'rfv2-corrected'})
    seed = None
    ripup, weight = False, None
    verify = choice(data['verify'], {'parity-registers', 'parity-auto'}) if 'verify' in data else None
    if verify and (transforms or timing_model != 'pinned-default' or
                   synthesis != ('explicit-registers' if verify == 'parity-registers' else 'auto-pipelined')):
        fail('parity verification requires the pinned default timing model and matching synthesis mode')
    if backend == 'fpgatool-vivado':
        if set(data) - {'synthesis', 'bitstream', 'verify'}:
            fail('Vivado uses its own route, transform and timing defaults')
    else:
        if timing_model == 'rfv2-corrected' and synthesis != 'explicit-registers':
            fail('rfv2-corrected generic implementation requires explicit-registers synthesis')
        if 'route' in data:
            route = table(data['route'], ('seed',), ('timing_ripup', 'timing_weight'))
            seed = integer(route['seed'], 1, 2**31 - 1)
            ripup = boolean(route.get('timing_ripup', False))
            if 'timing_weight' in route:
                weight = integer(route['timing_weight'], 1, 2**31 - 1)
    order = ('pad-bram-data-lanes', 'normalize-xc7', 'buffer-bram-inputs')
    if transforms != tuple(name for name in order if name in transforms):
        fail('transforms must follow pre-memory-map then post-map order')
    if 'buffer-bram-inputs' in transforms and 'normalize-xc7' not in transforms:
        fail('BRAM buffering requires normalize-xc7')
    if ('pad-bram-data-lanes' in transforms) != ('padding' in data):
        fail('padding transform requires explicit memory selection and count')
    names, marked, count = (), (), None
    if 'padding' in data:
        padding = table(data['padding'], ('names', 'count'), ('marked_names',))
        names = unique(array(padding['names'], string))
        marked = unique(array(padding.get('marked_names', []), string))
        count = integer(padding['count'], 1, 2**31 - 1)
        if not names and not marked:
            fail('padding requires at least one memory selector')
    parity = boolean(data.get('buffer_parity', False))
    if 'buffer_parity' in data and 'buffer-bram-inputs' not in transforms:
        fail('buffer_parity requires BRAM buffering')
    fixed = boolean(data.get('fixed_elaboration', False))
    if fixed and (backend != 'fpgatool-openxc7' or synthesis != 'explicit-registers' or verify):
        fail('fixed_elaboration requires unverified explicit-registers OpenXC7 synthesis')
    return Implementation(synthesis, bitstream, seed, transforms, timing_model, verify, names, marked, count, parity, fixed, ripup, weight)


def parse_acceptance(raw, implementation):
    data = table(raw, ('max_hold_violations', 'require_device_id', 'clocks'), ('checks', 'clock_free'))
    integer(data['max_hold_violations'], 0, 0)
    if not boolean(data['require_device_id']):
        fail('board acceptance requires device identity')
    clocks = data['clocks']
    clock_free = boolean(data.get('clock_free', False))
    if not isinstance(clocks, dict) or (not clocks and not clock_free):
        fail('board acceptance requires at least one clock role or explicit clock_free classification')
    if clock_free and (clocks or implementation.synthesis != 'explicit-registers'):
        fail('clock_free requires explicit-registers synthesis and empty clocks')
    for name, mhz in clocks.items():
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]*', name):
            fail(f'invalid clock role: {name!r}')
        if type(mhz) not in (int, float) or not 0 < mhz <= 1e6 or not math.isfinite(mhz):
            fail(f'invalid clock frequency for {name}')
    checks = unique(array(data.get('checks', []), lambda v: choice(v, CHECKS)))
    transform_checks = {'bram-transform-projection', 'bram-transform-retention'}
    if ('buffer-bram-inputs' in implementation.transforms) != transform_checks.issubset(checks):
        fail('BRAM buffering requires both projection and retention checks')
    if 'buffer-bram-inputs' not in implementation.transforms and transform_checks.intersection(checks):
        fail('BRAM transform checks require a BRAM transform')
    return Acceptance(0, True, tuple(sorted(clocks.items())), checks, clock_free)
