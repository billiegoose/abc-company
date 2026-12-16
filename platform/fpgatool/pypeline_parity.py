"""Replay the Basys 3 Pypeline sweep and check its final RTL against the fixture."""
import json
import math
from pathlib import Path
import re
import shlex
import subprocess
import sys

FIXTURE = Path(__file__).resolve().parents[2]/'toolchains/fpgatool/toolchain/tests/pypeline-parity/check.vhd'
TOP = Path('pipelinec/top')
HISTORY = TOP/'sweep_history.json'
TRANSCRIPT = Path('elaborate.log')
RTL_LIST = Path('pipelinec/vhdl_files.txt')
RTL_LOG = Path('verify-rtl.log')
CONFIRMATION = 'Running one confirmation synthesis with pipelining pinned from the previous pass...'
MIX = 'pypeline_design_mix_start_latency_0_max_latency_6'
TAG = 'pypeline_design_tag_latency_2'


def compiler_root(build):
    return Path('/workspace/build/basys3')/build.name


def rtl_inputs(build, read):
    prefix = compiler_root(build)
    files = [Path(name).relative_to(prefix) for name in read(RTL_LIST).split()]
    if (not files or len(set(files)) != len(files) or TOP/'top.vhd' not in files or
            any(not path.is_relative_to('pipelinec') or '..' in path.parts or path.suffix != '.vhd'
                for path in files)):
        raise ValueError('invalid final Pypeline VHDL closure')
    return files


def report_frequency(report, backend):
    if backend == 'openxc7':
        clocks = {clock: float(mhz) for clock, mhz in re.findall(
            r"Max frequency for clock '([^']+)': ([0-9.]+) MHz \((?:PASS|FAIL) at 100\.00 MHz\)",
            report)}
        if len(clocks) != 1 or 'Info: Program finished normally.' not in report:
            raise ValueError('missing completed 100 MHz OpenXC7 timing report')
        return next(iter(clocks.values()))
    slacks = re.findall(r'^Slack \((?:MET|VIOLATED)\)\s*:\s+(-?[0-9.]+)ns\s*\(', report, re.M)
    if (len(slacks) != 1 or 'Vivado v2024.2 ' not in report or 'Design Timing Summary' not in report or
            'Exiting Vivado' not in report or
            not re.search(r'^\s*Path Group:\s+clk_100p0\s*$', report, re.M) or
            not re.search(r'^\s*Requirement:\s+10\.000ns\s+\(clk_100p0 ', report, re.M)):
        raise ValueError('missing completed 100 MHz Vivado setup report')
    delay = 10 - float(slacks[0])
    if delay <= 0:
        raise ValueError('invalid Vivado path delay')
    return 1000 / delay


def candidate_report(build, backend, path, read, *, prefix_root=None):
    prefix_root = str(compiler_root(build)) if prefix_root is None else prefix_root
    report = read(path)
    prefix = 'vivado_' if backend == 'vivado' else 'open_tools_'
    candidate = 'top_' + path.stem.removeprefix(prefix)
    script = TOP/(candidate + ('.tcl' if backend == 'vivado' else '_yosys.ys'))
    expected = prefix_root+'/'+script.as_posix()
    if backend == 'vivado':
        commands = re.findall(r'^# Command line\s*:\s*(.+)$', report, re.M)
        argv = shlex.split(commands[0]) if len(commands) == 1 else []
        for flag, name in (('-log', prefix_root+'/'+path.as_posix()), ('-source', expected)):
            if argv.count(flag) != 1 or argv[argv.index(flag)+1:argv.index(flag)+2] != [name]:
                raise ValueError(f'Vivado report does not identify its candidate script: {path}')
    else:
        commands = re.findall(r"^-- Executing script file `([^']+)' --$", report, re.M)
        if commands != [expected]:
            raise ValueError(f'OpenXC7 report does not identify its candidate script: {path}')
    if not read(script).strip():
        raise ValueError(f'empty Pypeline candidate script: {script}')
    return report_frequency(report, backend)


def transcript_measurements(build, backend, text, *, prefix_root=None):
    prefix_root = str(compiler_root(build)) if prefix_root is None else prefix_root
    prefix = re.escape(prefix_root+'/'+TOP.as_posix())
    tool = 'vivado_' if backend == 'vivado' else 'open_tools_'
    launch = re.compile(rf'^(Running:|Reading log) {prefix}/({tool}[a-f0-9]+\.log)$')
    measured = re.compile(
        r'^\[sweep\] iter=(\d+) main=parity_auto goal=100\.00MHz got=([0-9.]+)MHz ')
    confirm = re.compile(r'^(PASS|FAIL) parity_auto: ([0-9.]+) MHz vs 100\.00 MHz goal \(confirmation run\)$')
    pending = None
    results = []
    seen = set()
    re_elaborated = confirming = False
    for line in text.splitlines():
        if 'Re-elaborating with Discovered Latencies' in line:
            re_elaborated = True
        if line == CONFIRMATION:
            confirming = re_elaborated
        match = launch.fullmatch(line)
        if match:
            if pending is not None:
                raise ValueError('Pypeline candidate has no recorded measurement')
            path = TOP/match[2]
            pending = path, confirming and match[1] == 'Running:' and path not in seen
            seen.add(path)
        iteration = measured.match(line)
        confirmation = confirm.fullmatch(line)
        if iteration or confirmation:
            if pending is None:
                raise ValueError('Pypeline measurement has no backend report')
            report, fresh_after_reelaboration = pending
            if confirmation and not fresh_after_reelaboration:
                raise ValueError('Pypeline confirmation requires a distinct backend invocation after re-elaboration')
            results.append((report, float((iteration or confirmation)[2]),
                            int(iteration[1]) if iteration else None))
            pending = None
    if pending is not None:
        raise ValueError('Pypeline candidate has no recorded measurement')
    return results


def sweep_evidence(build, backend, read, *, prefix_root=None):
    history = json.loads(read(HISTORY))
    main = history['mains']['parity_auto']
    final = main['final']
    iterations = main['iterations']
    text = read(TRANSCRIPT)
    measured = transcript_measurements(build, backend, text, prefix_root=prefix_root)
    if (history['schema_version'] != 2 or history['build_complete'] is not True or main['goal_mhz'] != 100 or
            len(iterations) < 3 or len(iterations) != len(measured) or
            final['source'] != 'confirmation_run' or final['met_basis'] != 'measured' or
            final['met'] is not True or final['iteration_index'] != len(iterations) - 1):
        raise ValueError('incomplete 100 MHz Pypeline sweep history')

    for index, ((report, logged_mhz, iteration), row) in enumerate(zip(measured, iterations, strict=True)):
        mhz = candidate_report(build, backend, report, read, prefix_root=prefix_root)
        if (row['index'] != index or row['main'] != 'parity_auto' or row['goal_mhz'] != 100 or
                (row['action'] == 'confirm') != (iteration is None) or
                row['iter'] != (1 if iteration is None else iteration) or
                not math.isclose(row['achieved_mhz'], logged_mhz, abs_tol=0.006) or
                not math.isclose(row['achieved_mhz'], mhz, abs_tol=0.006) or
                row['met'] is not (row['achieved_mhz'] >= 100)):
            raise ValueError(f'Pypeline history and timing evidence disagree for {report}')

    initial, confirmed = iterations[0], iterations[-1]
    seeded = final['seeded_from']
    choices = [row for row in iterations[:-1] if (row['run'], row['iter']) == (seeded['run'], seeded['iter'])]
    if (len(choices) != 1 or choices[0]['met'] is not True or not initial['action'].startswith('grow_auto_pipeline') or
            confirmed['action'] != 'confirm' or confirmed['met'] is not True or initial['met'] is not False or
            final['achieved_mhz'] != confirmed['achieved_mhz'] or final['run'] != confirmed['run']):
        raise ValueError('missing timing-driven latency change or passing confirmation')
    first = {row['key']: row['realized_latency'] for row in initial['auto_pipeline_regions']}
    chosen = {row['key']: row['realized_latency'] for row in choices[0]['auto_pipeline_regions']}
    stages = re.findall(rf'^AUTO_PIPELINE {MIX}: ([1-6]) clks$', text, re.M)
    if (not stages or 'Re-elaborating with Discovered Latencies' not in text or
            CONFIRMATION not in text or
            not re.search(r'^PASS parity_auto: .*\(confirmation run\)$', text, re.M) or
            first != {MIX: 0, TAG: 2} or chosen != {MIX: int(stages[-1]), TAG: 2}):
        raise ValueError('Pypeline transcript and discovered latencies disagree')
    if not re.search(r'^AUTO_FSM \S*tag_max_latency_12: .* latency (?:[1-9]|1[0-2])/12 max clks,', text, re.M):
        raise ValueError('expected a scheduled AUTO_FSM within the 12-cycle contract')
    return {'initial_mhz': initial['achieved_mhz'], 'confirmation_mhz': confirmed['achieved_mhz'],
            'mix_latency': chosen[MIX], 'fixed_latency': chosen[TAG]}


def immutable_inputs(root, mode):
    """Read the same ordered RTL and mapping command used by the map stage."""
    names = json.loads((root/'rtl-files.json').read_text())
    if (not names or len(names) != len(set(names)) or 'rtl/top/top.vhd' not in names
            or any(not isinstance(n, str) or not n.startswith('rtl/') or '..' in Path(n).parts
                   or Path(n).suffix != '.vhd' for n in names)):
        raise ValueError('invalid immutable parity RTL closure')
    files = [root/n for n in names]
    if any(not p.is_file() or p.resolve() != p for p in files):
        raise ValueError('missing or unsafe immutable parity RTL')
    command = (root/'rtl/top/top_yosys.ys').read_text().splitlines()
    if command != [' '.join(['ghdl', '--std=08', '-frelaxed', *('../'+n.removeprefix('rtl/') for n in names), '-e', 'top']),
                   'synth_xilinx -flatten -abc9 -arch xc7 -top top', 'write_json top.json']:
        raise ValueError('parity RTL differs from final mapping handoff')
    def read(relative):
        name = 'elaboration.log' if relative == TRANSCRIPT else relative.relative_to('pipelinec')
        path = root/'reports'/name
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f'missing or unsafe immutable parity evidence: {name}')
        return path.read_text()
    timing = sweep_evidence(root, 'openxc7', read, prefix_root='<stage-scratch>/build') if mode == 'parity-auto' else {}
    return files, timing


def fixture_result(text, timing):
    stages = timing.get('mix_latency', 0)
    if re.findall(r'PASS: 512 cycles, discovered stages =([0-9]+)$', text, re.M) != [str(stages)]:
        raise ValueError('GHDL fixture and Pypeline latency evidence disagree')
    return {'cycles': 512, 'mix_latency': stages, 'compiler_timing': timing}


def simulate(files, fixture, work, mode, timing):
    if mode not in ('parity-auto', 'parity-registers'):
        raise ValueError('unknown parity mode')
    stages = timing.get('mix_latency', 0)
    work.mkdir()
    common = ['--std=08', '-frelaxed']
    subprocess.run(['ghdl', '-i', *common, *files, fixture], cwd=work, check=True)
    subprocess.run(['ghdl', '-m', *common, 'parity_check'], cwd=work, check=True)
    subprocess.run(['ghdl', '-r', *common, 'parity_check', f'-gstages={stages}',
                    f"-gswept={str(mode == 'parity-auto').lower()}", '--assert-level=error'], cwd=work, check=True)


def main():
    build = Path(sys.argv[1]).resolve()
    mode, backend = sys.argv[2:4]
    if backend == 'immutable-openxc7':
        files, timing = immutable_inputs(build, mode)
        fixture, work = map(Path, sys.argv[4:])
    else:
        def read(relative):
            return (build/relative).read_text()
        timing = sweep_evidence(build, backend, read) if mode == 'parity-auto' else {}
        files = [build/name for name in rtl_inputs(build, read)]
        fixture, work = FIXTURE, build/'fixture-ghdl'
    if any(not path.is_file() or path.resolve() != path for path in files):
        raise ValueError('missing or unsafe Pypeline VHDL input')
    simulate(files, fixture, work, mode, timing)


if __name__ == '__main__':
    main()
