"""PipelineC RTL and the local, pinned VirtualBox Vivado batch environment."""
from contextlib import contextmanager
import json
import math
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import subprocess
import time

from build_manifest import digest, file_identity
from implementation import GENERIC, check_recipe_device, record_acceptance, record_compiler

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


MIB = 1024**2
GIB = 1024**3
# Bounds for the provisioned T18 host and this small Blink profile.
PODMAN_START_BYTES = 2 * GIB
NIX_PREFLIGHT_BYTES = 16 * MIB
COMPILER_CHECKOUT_BYTES = 512 * MIB
ELABORATION_BYTES = 2 * GIB
VM_BOOT_BYTES = 4 * GIB
GUEST_BATCH_BYTES = GIB
TRANSFER_OVERHEAD = 64 * 1024
BLINK_PORTS = ('clk_100p0', *(f'LD{i}' for i in range(16)), *(f'AN{i}' for i in range(4)),
               'CA', 'CB', 'CC', 'CD', 'CE', 'CF', 'CG', 'DP')


def pin_evidence(report, board_xdc):
    """Compare Vivado's routed package assignments with the canonical board map."""
    pairs = re.findall(r'^set_property LOC (\w+) \[get_ports (\w+)\]$', board_xdc, re.M)
    expected = {port: pin for pin, port in pairs if port in BLINK_PORTS}
    if len(expected) != len(BLINK_PORTS) or len(set(expected.values())) != len(BLINK_PORTS):
        raise ValueError('incomplete or ambiguous Basys 3 Blink board pin map')
    actual = {}
    for line in report.splitlines():
        columns = [column.strip() for column in line.split('|')]
        if len(columns) < 8 or columns[5] not in ('INPUT', 'OUTPUT', 'INOUT'):
            continue
        pin, port = columns[1:3]
        port = port.removesuffix('[0]')
        direction = 'INPUT' if port == 'clk_100p0' else 'OUTPUT'
        if port in actual or columns[5:7] != [direction, 'LVCMOS33']:
            raise ValueError(f'invalid Vivado pin report for {port}')
        actual[port] = pin
    if actual != expected:
        differences = sorted(port for port in actual.keys() | expected.keys()
                             if actual.get(port) != expected.get(port))
        raise ValueError(f'Vivado pins differ from Basys 3 board map: {", ".join(differences)}')
    return actual


def implementation_evidence(build, board_xdc):
    evidence = timing_evidence((build/'timing.tsv').read_text(), (build/'coverage.rpt').read_text())
    evidence['pins'] = pin_evidence((build/'pins.rpt').read_text(), board_xdc.read_text())
    return evidence


def check_storage(reservation, required, *paths):
    for path in paths:
        path = path.resolve()
        while not path.exists():
            path = path.parent
        reservation.check_scratch(path, required)


def podman_storage():
    info = json.loads(subprocess.check_output(
        ['podman', 'machine', 'inspect', '--format', '{{json .}}'], text=True, timeout=15))
    config = Path(info['ConfigDir']['Path']) / (info['Name'] + '.json')
    backing = Path(json.loads(config.read_text())['ImagePath']['Path']).resolve(strict=True)
    return config, backing


def nix_profile(tool):
    flake = tool.ROOT/'toolchain'
    inputs = ('flake.nix', 'flake.lock', 'compat/nextpnr-xilinx',
              'patches/openxc7-xdc-pullup-normalization.patch',
              'patches/openxc7-mmcm-fasm-with-tests.patch')
    key = digest([tool.lock_config()['container']['nix_image'], 'x86_64-linux',
                  [file_identity(flake/name, flake) for name in inputs]])
    return f'/nix/var/nix/profiles/fpgatool-vivado-{key}'


NIX_OFFLINE = ['nix', '--extra-experimental-features', 'nix-command flakes read-only-local-store',
               '--store', 'local?read-only=true', '--offline',
               '--option', 'substitute', 'false', '--option', 'max-jobs', '0',
               '--option', 'builders', '', '--option', 'flake-registry', '']


def require_nix_closure(tool, build, reservation, podman_volumes, profile):
    check_storage(reservation, NIX_PREFLIGHT_BYTES, build, *podman_volumes)
    # Podman creates an unnamed/missing named volume on run. Check first.
    if subprocess.run(['podman', 'volume', 'exists', tool.NIX_VOLUME]).returncode != 0:
        raise ValueError('Vivado Nix volume is missing; provision the pinned profile first')
    image = tool.lock_config()['container']['nix_image']
    probe = ['podman', 'run', '--rm', '--pull=never', '--network=none',
             '-v', f'{tool.NIX_VOLUME}:/nix:ro', image, 'sh', '-ec',
             'test "$(uname -m)" = x86_64; path=$(readlink -f "$1"); test -f "$path"; '
             'shift; closure=$("$@" path-info --recursive "$path"); '
             'for entry in $closure; do test -e "$entry"; done; printf "%s\n" "$path"',
             'check-profile', profile, *NIX_OFFLINE]
    result = subprocess.run(probe, text=True, capture_output=True, timeout=45)
    path = result.stdout.strip()
    if result.returncode or not re.fullmatch(r'/nix/store/[0-9a-z]{32}-[^/\s]+-env', path):
        raise ValueError(f'Vivado Nix profile unavailable: {profile}. Provision it before building. '
                         f'{result.stderr.strip()}')
    return path


def transfer_bytes(sizes):
    # Round each file conservatively for allocation and metadata, plus one log.
    return sum(size + TRANSFER_OVERHEAD for size in sizes) + TRANSFER_OVERHEAD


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


def stage_rtl(build, container_path, reservation):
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
    scripts = ('blink.xdc', 'implement.tcl', 'bitstream.tcl')
    sizes = [(root/name).stat().st_size for name in ordered]
    sizes.extend((PROFILE/name).stat().st_size for name in scripts)
    check_storage(reservation, transfer_bytes(sizes), build)
    staged.mkdir()
    for index, name in enumerate(ordered):
        shutil.copyfile(root/name, staged/f'hdl-{index:04d}.vhd')
    for name in scripts:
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
    def machine_info():
        return subprocess.check_output(['VBoxManage', 'showvminfo', VM, '--machinereadable'],
                                       text=True, timeout=15)

    @classmethod
    def state(cls):
        return re.search(r'^VMState="([^"]+)"$', cls.machine_info(), re.M)[1]

    def check_storage(self, required):
        info = self.machine_info()
        locations = re.findall(r'^(?:CfgFile|LogFldr|SnapFldr|".+-\d+-\d+")="(/[^"]+)"$', info, re.M)
        if not locations or not any(path.endswith('.vdi') for path in locations):
            raise ValueError('cannot establish the Vivado VM backing volumes')
        check_storage(self.reservation, required, self.build, *(Path(path) for path in locations))

    def check_guest_space(self, required, path):
        result = self.remote(f'df -PB1 -- {shlex.quote(path)}', check=True, capture_output=True)
        available = int(result.stdout.splitlines()[-1].split()[3])
        if available < required:
            raise ValueError(f'Vivado guest {path} needs {required} bytes of free space')


    @contextmanager
    def session(self):
        self.check_storage(VM_BOOT_BYTES)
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

    def upload(self, staged):
        files = sorted(staged.iterdir())
        required = transfer_bytes(path.stat().st_size for path in files)
        self.check_storage(required)
        self.check_guest_space(required, self.path)
        self.transfer([str(path) for path in files], f'{HOST}:{self.path}/')

    def collect(self, names):
        # Enumerate only known regular files inside our exclusive guest directory.
        command = f'cd {shlex.quote(self.path)} && for name in {" ".join(names)}; do ' + (
            'if test -f "$name" && test ! -L "$name"; then stat -c "%n %s" -- "$name"; fi; done')
        listing = self.remote(command, check=True, capture_output=True).stdout.splitlines()
        found = {}
        for row in listing:
            name, _, size = row.partition(' ')
            if name not in names or name in found or not size.isascii() or not size.isdecimal():
                raise ValueError('unexpected guest artifact inventory')
            found[name] = int(size)
        if found:
            check_storage(self.reservation, transfer_bytes(found.values()), self.build)
            self.transfer([f'{HOST}:{self.path}/{name}' for name in found], str(self.build))
            for name, size in found.items():
                if (self.build/name).stat().st_size != size:
                    raise ValueError(f'Vivado guest artifact changed during collection: {name}')

    def batch(self, name):
        self.check_storage(GUEST_BATCH_BYTES)
        self.check_guest_space(GUEST_BATCH_BYTES, self.path)
        self.check_guest_space(GUEST_BATCH_BYTES, '/tmp')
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
    podman_volumes = podman_storage()
    check_storage(reservation, PODMAN_START_BYTES, build, *podman_volumes)
    attempt.stage('podman', tool.ensure_podman)
    profile = nix_profile(tool)
    environment = attempt.stage('nix-closure', lambda: require_nix_closure(
        tool, build, reservation, podman_volumes, profile))
    attempt.data['toolchain']['vivado_nix_environment'] = {'profile': profile, 'store_path': environment}
    check_storage(reservation, COMPILER_CHECKOUT_BYTES, build, tool.CACHE_DIR)
    compiler = attempt.stage('compiler-checkout', tool.ensure_pipelinec)
    record_compiler(attempt, compiler)
    container = tool.container_design_path
    part, chipdb = options['device']['part'], options['device']['chipdb']
    if part != 'xc7a35tcpg236-1':
        raise ValueError('Vivado Blink requires xc7a35tcpg236-1')
    guest = Guest(reservation, build)
    prefix = tool.podman_base(pipelinec_dir=compiler)
    volume = prefix.index(f'{tool.NIX_VOLUME}:/nix')
    prefix[volume] += ':ro'
    container_name = 'abc-' + build.name
    prefix[2:2] = ['--pull=never', '--network=none', '--name', container_name]
    argv = prefix + NIX_OFFLINE + ['develop', environment, '--command', 'bash', container(GENERIC/'elaborate.sh'), '/opt/PipelineC',
                     container(recipe.entry), container(build), options['constraints'], part, chipdb, '--comb']
    log = build/'elaborate.log'

    def elaborate():
        check_storage(reservation, ELABORATION_BYTES, build, *podman_volumes)
        try:
            guest.run(argv, log).check_returncode()
        except BaseException:
            subprocess.run(['podman', 'stop', '--ignore', '--time', '3', container_name],
                           check=True, timeout=15)
            raise

    attempt.stage('elaborate', elaborate, argv=argv, log=log)
    staged = attempt.stage('stage-rtl', lambda: stage_rtl(build, container(build/'pipelinec'), reservation))
    with guest.session():
        attempt.stage('upload', lambda: guest.upload(staged))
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
        board_xdc = tool.ROOT / tool.board_config(recipe.board)['backend']['constraints']
        evidence = attempt.stage('acceptance', lambda: implementation_evidence(build, board_xdc))
        record_acceptance(attempt, evidence)

        def pack():
            result = guest.batch('bitstream')
            guest.collect(('bitstream.log', 'bitstream.jou', 'output.bit'))
            result.check_returncode()
        attempt.stage('pack', pack)
    reservation.check_scratch(build, 0)

    def publish():
        bit = build/'output.bit'
        check_recipe_device(bit, part, recipe)
        bit.rename(build/(options['bitstream']+'.bit'))
    attempt.stage('device-identity-and-publish', publish)
