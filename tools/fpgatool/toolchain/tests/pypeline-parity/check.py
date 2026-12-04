"""Check the final compiler RTL and, for swept builds, its timing feedback."""
import json
from pathlib import Path
import re
import subprocess
import sys


def discovered_latency(build, backend):
    top = build/'pipelinec/top'
    history = json.loads((top/'sweep_history.json').read_text())
    final = history['mains']['parity_auto']['final']
    if not history['build_complete'] or not final['met'] or final['achieved_mhz'] < 100:
        raise ValueError('Pypeline did not meet its 100 MHz sweep goal')
    text = (build/'elaborate.log').read_text()
    stages = re.findall(r'^AUTO_PIPELINE \S*mix_start_latency_0_max_latency_6: ([1-6]) clks$', text, re.M)
    if not stages or 'Re-elaborating with Discovered Latencies' not in text or not re.search(
            r'^PASS parity_auto: .*\(confirmation run\)$', text, re.M):
        raise ValueError('expected a nonzero swept latency and passing pin-and-confirm after re-elaboration')
    if not re.search(r'^AUTO_FSM \S*tag_max_latency_12: .* latency (?:[1-9]|1[0-2])/12 max clks,', text, re.M):
        raise ValueError('expected a scheduled AUTO_FSM within the 12-cycle contract')
    if backend == 'vivado':
        reports = (path.read_text().lower() for path in top.glob('vivado*.log'))
        if not any('vivado v2024.2 ' in report and 'design timing summary' in report for report in reports):
            raise ValueError('Pypeline Vivado timing report missing')
    return int(stages[-1])


def main():
    build = Path(sys.argv[1]).resolve()
    mode, backend = sys.argv[2:]
    swept = mode == 'parity-auto'
    stages = discovered_latency(build, backend) if swept else 0
    vhdl = build/'pipelinec/vhdl_files.txt'
    files = [Path(name) for name in vhdl.read_text().split()]
    if not files or any(not file.is_relative_to(vhdl.parent) or not file.is_file() for file in files):
        raise ValueError('invalid final VHDL closure')
    work = build/'fixture-ghdl'
    work.mkdir()
    ghdl = ['ghdl']
    common = ['--std=08', '-frelaxed']
    subprocess.run(ghdl + ['-i', *common, *files, Path(__file__).with_name('check.vhd')],
                   cwd=work, check=True)
    subprocess.run(ghdl + ['-m', *common, 'parity_check'], cwd=work, check=True)
    subprocess.run(ghdl + ['-r', *common, 'parity_check', f'-gstages={stages}',
                           f'-gswept={str(swept).lower()}', '--assert-level=error'],
                   cwd=work, check=True)


if __name__ == '__main__':
    main()
