"""Independent final timing acceptance for the split raster OpenXC7 adapter."""
import json
import math
from pathlib import Path
import sys


class TimingError(ValueError):
    pass


LEGACY_CLOCKS = {'clk_148p5': 148.5, 'clk_74p25': 74.25}
JTAG_SUFFIXES = {'jtag_drck': '.drck', 'jtag_update': '.update'}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise TimingError(f'Duplicate JSON key: {key}')
        result[key] = value
    return result


def frequency(value):
    return type(value) in (float, int) and 0 < value <= 1e6 and math.isfinite(value)


def check_timing(report, route_log, required):
    """Match roles uniquely, check all reported setup and reject hold failures.

    nextpnr names the JTAG command bridge clock nets with generated hierarchical
    prefixes and stable final DRCK/UPDATE port names. Do not pin the generated
    prefix or infer either role from its frequency. Both must belong to the same
    bridge and each must have exactly one reported match.
    """
    if not isinstance(required, dict) or required not in (
            LEGACY_CLOCKS, dict(LEGACY_CLOCKS, jtag_drck=12.0, jtag_update=12.0)):
        raise TimingError('Unsupported raster clock contract')
    clocks = report.get('fmax') if isinstance(report, dict) else None
    if not isinstance(clocks, dict) or not clocks:
        raise TimingError('Missing routed fmax clock report')
    matched = {}
    for role, mhz in required.items():
        if role in JTAG_SUFFIXES:
            names = [name for name in clocks if name.endswith(JTAG_SUFFIXES[role])]
        else:
            names = [name for name in clocks if name == role]
        if len(names) != 1:
            raise TimingError(f'Required clock role {role}: expected exactly one match, found {len(names)} ({names})')
        name = names[0]
        clock = clocks[name]
        if (not isinstance(clock, dict) or not frequency(clock.get('constraint')) or
                abs(clock['constraint'] - mhz) >= 0.002):
            raise TimingError(f'Incorrect constraint for {role} ({name}); expected {mhz} MHz')
        matched[role] = name
    if 'jtag_drck' in matched and (matched['jtag_drck'].rsplit('.', 1)[0] !=
                                   matched['jtag_update'].rsplit('.', 1)[0]):
        raise TimingError('JTAG DRCK and UPDATE clock roles refer to different bridges')
    for name, clock in clocks.items():
        if (not isinstance(clock, dict) or not frequency(clock.get('achieved')) or
                not frequency(clock.get('constraint'))):
            raise TimingError(f'Invalid routed clock report: {name}')
        if clock['achieved'] < clock['constraint']:
            raise TimingError(f'Failed setup constraint: {name}')
    if 'Hold/min time violation' in route_log:
        raise TimingError('Routed hold timing failed')
    return matched


def main(argv):
    report_path, log_path, contract = argv
    try:
        required = json.loads(contract, object_pairs_hook=unique_object) if contract else LEGACY_CLOCKS
        report = json.loads(Path(report_path).read_text(), object_pairs_hook=unique_object)
        matched = check_timing(report, Path(log_path).read_text(), required)
    except (ValueError, OSError) as exc:
        raise SystemExit(f'Raster timing acceptance failed: {exc}') from exc
    for role, name in sorted(matched.items()):
        print(f'Required clock {role}: {name} ({report["fmax"][name]["constraint"]:.6f} MHz)')


if __name__ == '__main__':
    main(sys.argv[1:])
