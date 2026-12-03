"""PipelineC RTL and the local, pinned VirtualBox Vivado batch environment."""
from contextlib import contextmanager
import math
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import subprocess
import time

from implementation import GENERIC, acceptance, nix_prefix, record_acceptance, record_compiler

PROFILE = GENERIC.parent / 'vivado'
VM = 'abc-vivado-2024.2'
HOST = 'vivado@127.0.0.1'
VIVADO = '/opt/Xilinx/Vivado/2024.2/bin/vivado'
PHASES = ('synthesize', 'constraints', 'optimize', 'place', 'route', 'report')
REPORTS = ('version.txt', 'phases.tsv', 'timing.tsv', 'pins.rpt', 'clocks.rpt', 'route.rpt',
           'utilization.rpt', 'timing.rpt', 'coverage.rpt', 'drc.rpt', 'synth.dcp',
           'opt.dcp', 'placed.dcp', 'routed.dcp', 'implement.log', 'implement.jou')
COVERAGE = ('no_clock', 'constant_clock', 'pulse_width_clock', 'unconstrained_internal_endpoints',
            'multiple_clock', 'generated_clocks', 'loops', 'latch_loops', 'partial_input_delay',
            'partial_output_delay', 'no_input_delay', 'no_output_delay')


def timing_evidence(report, coverage):
    pairs = re.findall(r'^(routed|max|min)\t([^\t\n]+)$', report, re.M)
    fields = dict(pairs)
    if len(pairs) != 3 or set(fields) != {'routed', 'max', 'min'}:
        raise ValueError('incomplete Vivado routing or setup/hold timing evidence')
    if fields['routed'] != '1':
        raise ValueError('Vivado routing incomplete')
    counts = {}
    for name in COVERAGE:
        matches = re.findall(r'^\s*\d+\.\s+checking ' + name + r'\s+\((\d+)\)', coverage, re.M | re.I)
        if not matches or len(set(matches)) != 1:
            raise ValueError(f'missing or ambiguous Vivado timing coverage for {name}')
        counts[name] = int(matches[0])
    # The reviewed profile has only indicator outputs and explicitly exempts them.
    if any(counts[name] for name in COVERAGE if name != 'no_output_delay'):
        raise ValueError(f'incomplete Vivado timing coverage: {counts}')
    slack = {}
    for delay, check in (('max', 'setup'), ('min', 'hold')):
        slack[check] = float(fields[delay])
        if not math.isfinite(slack[check]) or slack[check] < 0:
            raise ValueError(f'Vivado {check} failure: {slack[check]} ns')
    return {'routing': 'passed', 'setup': 'passed', 'hold': 'passed', 'hold_violations': 0,
            'slack_ns': slack, 'coverage': counts, 'matched_clocks': {'board': 'clk_100p0'}}


def stage_rtl(build, container_path):
    # The pinned final command specifies the exact RTL closure. Only its GHDL
    # input list is consumed. Vivado performs its own mapping and optimization.
    root = build/'pipelinec'
    lines = (root/'top/top_yosys.ys').read_text().splitlines()
    prefix = PurePosixPath(container_path)
    command = shlex.split(lines[0]) if lines else []
    if command[:3] != ['ghdl', '--std=08', '-frelaxed'] or command[-2:] != ['-e', 'top']:
        raise ValueError('unexpected PipelineC RTL handoff')
    files = [PurePosixPath(name).relative_to(prefix) for name in command[3:-2]]
    if len(set(files)) != len(files) or not files or any(
            '..' in name.parts or name.suffix != '.vhd' or not (root/name).is_file()
            or not (root/name).resolve().is_relative_to(root.resolve()) for name in files):
        raise ValueError('invalid PipelineC VHDL inputs')
    if (root/'clocks.py').read_text().strip() != 'ctx.addClock("clk_100p0", 100.0)':
        raise ValueError('generated clock inventory differs from the 100 MHz Blink XDC')
    # GHDL imports entities before elaborating. Vivado reads dependencies
    # first. Blink's generated list places packages/FIFOs before its instances.
    top = PurePosixPath('top/top.vhd')
    split = files.index(top)
    ordered = files[:split] + list(reversed(files[split:]))
    staged = build/'vivado-inputs'
    staged.mkdir()
    for index, name in enumerate(ordered):
        shutil.copyfile(root/name, staged/f'hdl-{index:04d}.vhd')
    for name in ('blink.xdc', 'implement.tcl', 'bitstream.tcl'):
        shutil.copyfile(PROFILE/name, staged/name)
    return staged


class Guest:
    def __init__(self, reservation, build):
        self.reservation = reservation
        self.build = build
        base = Path.home()/'.local/share/abc-company/vivado/2024.2'
        self.options = ['-i', str(base/'guest_ed25519'), '-oIdentitiesOnly=yes', '-oBatchMode=yes',
                        '-oStrictHostKeyChecking=yes', f'-oUserKnownHostsFile={base/"known_hosts"}',
                        '-oConnectTimeout=5', '-oServerAliveInterval=5', '-oServerAliveCountMax=2']
        self.ssh = ['ssh', '-nT', *self.options, '-p', '22218', HOST]
        self.path = '/dev/shm/abc-' + build.name

    def remote(self, command, **kwargs):
        return subprocess.run(self.ssh + [command], timeout=15, text=True, **kwargs)

    @staticmethod
    def state():
        info = subprocess.check_output(['VBoxManage', 'showvminfo', VM, '--machinereadable'],
                                       text=True, timeout=15)
        return re.search(r'^VMState="([^"]+)"$', info, re.M)[1]

    @contextmanager
    def session(self):
        self.reservation.check_scratch(self.build, 0)
        if self.state() != 'poweroff':
            raise ValueError(f'{VM} must be powered off before an admitted build')
        try:
            subprocess.run(['VBoxManage', 'startvm', VM, '--type', 'headless'], check=True, timeout=30)
            for _ in range(30):
                self.reservation.check_scratch(self.build, 0)
                if self.remote('true', capture_output=True).returncode == 0:
                    break
                time.sleep(2)
            else:
                raise ValueError('Vivado guest SSH readiness timed out')
            self.remote('test "$(findmnt -n -o UUID -T /opt/Xilinx)" = '
                        '1334032c-987a-4d68-9fd4-36086244cd8a && '
                        f'test -x {VIVADO} && umask 077 && mkdir -- {shlex.quote(self.path)}',
                        check=True)
            yield
        finally:
            if self.state() != 'poweroff':
                try:
                    stopped = self.remote('sudo -n shutdown -h now', capture_output=True).returncode == 0
                except subprocess.TimeoutExpired:
                    stopped = False
                if not stopped and self.state() != 'poweroff':
                    subprocess.run(['VBoxManage', 'controlvm', VM, 'acpipowerbutton'],
                                   check=True, timeout=15)
                for _ in range(60):
                    if self.state() == 'poweroff':
                        break
                    time.sleep(1)
                else:
                    raise ValueError(f'{VM} is still active; retain the capacity lease until shut down')

    def run(self, argv, log):
        with log.open('ab') as stream, subprocess.Popen(
                argv, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT) as process:
            deadline = time.monotonic() + 630
            try:
                while True:
                    self.reservation.check_scratch(self.build, 0)
                    try:
                        return subprocess.CompletedProcess(argv, process.wait(timeout=1))
                    except subprocess.TimeoutExpired:
                        if time.monotonic() >= deadline:
                            raise ValueError(f'Vivado guest command timed out; see {log}')
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()

    def transfer(self, sources, destination):
        result = self.run(['scp', '-B', *self.options, '-P', '22218', *sources, destination],
                          self.build/'transfer.log')
        result.check_returncode()

    def collect(self, names):
        # Enumerate only known regular files inside our exclusive guest directory.
        command = f'cd {shlex.quote(self.path)} && for name in {" ".join(names)}; do ' + (
            'if test -f "$name" && test ! -L "$name"; then printf "%s\\n" "$name"; fi; done')
        found = self.remote(command, check=True, capture_output=True).stdout.splitlines()
        if not set(found) <= set(names):
            raise ValueError('unexpected guest artifact name')
        if found:
            self.transfer([f'{HOST}:{self.path}/{name}' for name in found], str(self.build))

    def batch(self, name):
        command = (f'cd {shlex.quote(self.path)} && umask 077 && ulimit -f 65536 && '
                   f'timeout -k 10 600 {VIVADO} -mode batch -source {name}.tcl '
                   f'-log {name}.log -journal {name}.jou')
        return self.run(self.ssh + [command], self.build/(name+'-ssh.log'))


def phase_records(log):
    rows = []
    for expected, line in zip(PHASES, log.splitlines(), strict=False):
        name, status, duration = line.split('\t')
        if name != expected or status not in ('0', '1') or not duration.isdecimal():
            raise ValueError('invalid Vivado phase evidence')
        rows.append({'name': name, 'status': 'passed' if status == '0' else 'failed',
                     'duration_ms': int(duration)})
    if len(rows) != len(log.splitlines()):
        raise ValueError('unexpected Vivado phase evidence')
    return rows


def run_vivado(tool, build, recipe, attempt, reservation):
    options = attempt.data['options']
    if dict(recipe.acceptance.clocks) != {'board': 100.0}:
        raise ValueError('Vivado Blink requires the 100 MHz board clock contract')
    reservation.check_scratch(build, 0)
    attempt.stage('podman', tool.ensure_podman)
    attempt.stage('nix-volume', tool.ensure_nix_volume)
    compiler = attempt.stage('compiler-checkout', tool.ensure_pipelinec)
    record_compiler(attempt, compiler)
    container = tool.container_design_path
    part, chipdb = options['device']['part'], options['device']['chipdb']
    if part != 'xc7a35tcpg236-1':
        raise ValueError('Vivado Blink requires xc7a35tcpg236-1')
    attempt.command(tool, 'elaborate', nix_prefix(tool, compiler) + [
        'bash', container(GENERIC/'elaborate.sh'), '/opt/PipelineC', container(recipe.entry),
        container(build), options['constraints'], part, chipdb, '--comb'], log_path=build/'elaborate.log')
    staged = attempt.stage('stage-rtl', lambda: stage_rtl(build, container(build/'pipelinec')))
    guest = Guest(reservation, build)
    with guest.session():
        attempt.stage('upload', lambda: guest.transfer([str(path) for path in sorted(staged.iterdir())],
                                                       f'{HOST}:{guest.path}/'))
        def implement():
            guest.batch('implement').check_returncode()

        try:
            attempt.stage('vivado-batch', implement)
        finally:
            attempt.stage('collect-implementation', lambda: guest.collect(REPORTS))
            if (build/'phases.tsv').is_file():
                attempt.data['stages'].extend(phase_records((build/'phases.tsv').read_text()))
                attempt.write()
        phases = phase_records((build/'phases.tsv').read_text())
        if [row['name'] for row in phases if row['status'] == 'passed'] != list(PHASES):
            raise ValueError('incomplete Vivado implementation phases')
        if any(not (build/name).stat().st_size for name in REPORTS):
            raise ValueError('empty Vivado implementation artifact')
        attempt.data['toolchain']['vivado'] = (build/'version.txt').read_text().splitlines()[0]
        evidence = attempt.stage('acceptance', lambda: timing_evidence(
            (build/'timing.tsv').read_text(), (build/'coverage.rpt').read_text()))
        record_acceptance(attempt, evidence)

        def pack():
            result = guest.batch('bitstream')
            guest.collect(('bitstream.log', 'bitstream.jou', 'output.bit'))
            result.check_returncode()
        attempt.stage('pack', pack)
    reservation.check_scratch(build, 0)

    def publish():
        bit = build/'output.bit'
        acceptance.check_device(bit, part, vivado=True)
        bit.rename(build/(options['bitstream']+'.bit'))
    attempt.stage('device-identity-and-publish', publish)
