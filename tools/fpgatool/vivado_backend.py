"""PipelineC RTL and the local, pinned Podman Vivado batch environment."""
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
from implementation import GENERIC, acceptance

PROFILE = GENERIC.parent / 'vivado'
RUNTIME = 'localhost/abc-vivado-runtime:2024.2'
INSTALLATION = '.local/share/abc-company/vivado/2024.2/vivado.squashfs'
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
GUEST_STATE_BYTES = 16 * MIB
GUEST_BATCH_BYTES = GIB
TRANSFER_OVERHEAD = 64 * 1024
BLINK_PORTS = acceptance.INDICATOR_PORTS


def pin_evidence(report, board_xdc):
    """Compare Vivado's routed package assignments with the canonical board map."""
    expected = acceptance.indicator_pin_map(board_xdc)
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
    evidence['resources'] = resource_evidence((build/'utilization.rpt').read_text())
    return evidence


def resource_evidence(report):
    limits = {'Slice LUTs': 20800, 'LUT as Memory': 9600, 'Slice Registers': 41600,
              'Block RAM Tile': 50, 'DSPs': 90, 'Bonded IOB': len(BLINK_PORTS),
              'BUFGCTRL': 1, 'MMCME2_ADV': 0, 'PLLE2_ADV': 0}
    evidence = {}
    for name, limit in limits.items():
        rows = re.findall(r'^\|\s*' + re.escape(name) + r'\s*\|\s*(\d+(?:\.5)?)\s*\|', report, re.M)
        counts = {float(row) for row in rows}
        if len(counts) != 1:
            raise ValueError(f'missing or inconsistent Vivado resource count: {name}')
        used = counts.pop()
        if used > limit or (name == 'Bonded IOB' and used != limit):
            raise ValueError(f'Vivado resource acceptance failed: {name} ({used:g}, limit {limit})')
        evidence[name] = {'used': used, 'limit': limit}
    return evidence


def check_storage(reservation, required, *paths):
    for path in paths:
        path = path.resolve()
        while not path.exists():
            path = path.parent
        reservation.check_scratch(path, required)


def monitor_command(argv, log, check, *, seconds):
    """Check capacity while the container client is active and after it exits."""
    with log.open('ab') as stream, subprocess.Popen(
            argv, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT) as process:
        deadline = None if seconds is None else time.monotonic() + seconds
        try:
            while True:
                check()
                try:
                    code = process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    if deadline is not None and time.monotonic() >= deadline:
                        raise ValueError(f'FPGA command timed out; see {log}')
                else:
                    check()
                    return subprocess.CompletedProcess(argv, code)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()


def remove_container(name, *, quiet=False):
    # A capacity failure leaves a limited write margin. Skip the default
    # ten-second grace period so the guest writer stops promptly.
    subprocess.run(['podman', 'rm', '--force', '--ignore', '--time=0', name], check=True, timeout=20,
                   **({'stdout': subprocess.DEVNULL} if quiet else {}))


def podman_storage():
    info = json.loads(subprocess.check_output(
        ['podman', 'machine', 'inspect', '--format', '{{json .}}'], text=True, timeout=15))
    config = Path(info['ConfigDir']['Path']) / (info['Name'] + '.json')
    backing = Path(json.loads(config.read_text())['ImagePath']['Path']).resolve(strict=True)
    return config, backing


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


def stage_rtl(build, container_path, reservation, *, native=False):
    # The pinned final command specifies the exact RTL closure. Only its GHDL
    # input list is consumed. Vivado performs its own mapping and optimization.
    root = build/'pipelinec'
    prefix = PurePosixPath(container_path)
    if native:
        names = (root/'vhdl_files.txt').read_text().split()
        clocks = (root/'clocks.xdc').read_text().splitlines()
        if any(line.startswith('set_multicycle_path ') for line in clocks):
            raise ValueError('Vivado board profile does not admit MULTI_CYCLE or AUTO_MULTI_CYCLE; '
                             'their setup and hold constraints need a reviewed implementation profile')
        if clocks != ['create_clock -add -name clk_100p0 -period 10.0 -waveform {0 5.0} [get_ports {clk_100p0}]']:
            raise ValueError('Vivado board profile requires only the 100 MHz Basys 3 oscillator')
    else:
        lines = (root/'top/top_yosys.ys').read_text().splitlines()
        command = shlex.split(lines[0]) if lines else []
        if command[:3] != ['ghdl', '--std=08', '-frelaxed'] or command[-2:] != ['-e', 'top']:
            raise ValueError('unexpected PipelineC RTL handoff')
        names = command[3:-2]
        if (root/'clocks.py').read_text().strip() != 'ctx.addClock("clk_100p0", 100.0)':
            raise ValueError('generated clock inventory differs from the 100 MHz Blink XDC')
    files = [PurePosixPath(name).relative_to(prefix) for name in names]
    if len(set(files)) != len(files) or not files or any(
            '..' in name.parts or name.suffix != '.vhd' or not (root/name).is_file()
            or not (root/name).resolve().is_relative_to(root.resolve()) for name in files):
        raise ValueError('invalid PipelineC VHDL inputs')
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


class VivadoContainer:
    def __init__(self, reservation, build, podman_volumes, *,
                 batch_seconds=None, memory_gib=None, file_size_mib=None, bounded=False):
        self.reservation = reservation
        self.build = build
        self.podman_volumes = podman_volumes
        self.batch_seconds = batch_seconds
        self.memory_gib = memory_gib
        self.file_size_mib = file_size_mib
        self.bounded = bounded
        self.mount_dir = '/var/tmp/abc-vivado-' + build.name
        self.mount = self.mount_dir + '/Xilinx'
        self.staged = build/'vivado-inputs'

    def machine(self, *argv, timeout=30, **kwargs):
        command = ['podman', 'machine', 'ssh', shlex.join(argv)]
        return subprocess.run(command, check=True, timeout=timeout, **kwargs)

    def check_guest_storage(self, path, required):
        if not isinstance(path, str) or not PurePosixPath(path).is_absolute():
            raise ValueError('cannot establish the Podman guest storage path')
        result = self.machine('df', '-B1', '--output=avail', '--', path,
                              capture_output=True, text=True)
        rows = result.stdout.splitlines()
        if len(rows) != 2 or not re.fullmatch(r'[0-9]+', rows[1].strip()):
            raise ValueError(f'cannot measure free space in Podman guest at {path}')
        available = int(rows[1])
        if available < required:
            raise ValueError(f'Podman guest {path} needs {required} free bytes; {available} available')

    @contextmanager
    def session(self):
        self.check_guest_storage('/var/tmp', GUEST_STATE_BYTES)
        try:
            self.machine('test', '-f', INSTALLATION)
        except subprocess.CalledProcessError as exc:
            raise ValueError(f'Vivado installation missing in Podman machine: ~/{INSTALLATION}. '
                             'See toolchain/vivado/README.md') from exc
        self.image = subprocess.check_output(
            ['podman', 'image', 'inspect', '--format', '{{.Id}}', RUNTIME],
            text=True, timeout=15).strip()
        self.machine('mkdir', '-m', '700', '--', self.mount_dir)
        try:
            self.machine('mkdir', '--', self.mount)
            self.machine('sudo', '-n', 'mount', '-t', 'squashfs',
                         '-o', 'loop,ro,nodev,nosuid', '--', INSTALLATION, self.mount)
            yield
        finally:
            # rmdir also fails closed if a mount command timed out but left a mount.
            self.machine('sh', '-ec',
                         'if test -d "$1"; then '
                         'if mountpoint -q -- "$1"; then sudo -n umount -- "$1"; fi; '
                         'rmdir -- "$1"; fi; rmdir -- "$2"',
                         'cleanup-vivado', self.mount, self.mount_dir)

    def run(self, argv, log):
        return monitor_command(
            argv, log, lambda: check_storage(self.reservation, 0, self.build, *self.podman_volumes),
            seconds=None if self.batch_seconds is None else self.batch_seconds + 30)

    def collect(self, names):
        for name in names:
            artifact = self.staged/name
            if artifact.is_file() and not artifact.is_symlink():
                artifact.rename(self.build/name)

    def container_prefix(self, name, *mounts, workdir='/work'):
        check_storage(self.reservation, GUEST_BATCH_BYTES, self.build, *self.podman_volumes)
        store = json.loads(subprocess.check_output(
            ['podman', 'info', '--format', '{{json .Store}}'], text=True, timeout=15))
        self.check_guest_storage(store.get('graphRoot'), GUEST_BATCH_BYTES)
        self.check_guest_storage(store.get('runRoot'), GUEST_STATE_BYTES)
        # Podman's guest log cap is separate from the attached host transcript.
        # Parallel synthesis can orphan Vivado workers. Reap them so the
        # parent process can observe that their PIDs have exited.
        writes = (['--log-driver=none', '--read-only-tmpfs=false'] if self.bounded else
                  ['--log-driver=none', '--tmpfs', '/tmp:rw,nosuid,nodev,mode=1777'])
        return ['podman', 'run', '--rm', '--init', '--pull=never', '--network=none',
                '--name', name, *writes,
                '--security-opt', 'label=disable',
                '--security-opt', 'no-new-privileges', '--cap-drop=all',
                '--userns=keep-id:uid=1000,gid=1000', '--user=1000:1000',
                '--read-only',
                *([f'--memory={self.memory_gib}g'] if self.memory_gib is not None else []), f'--workdir={workdir}',
                '-v', f'{self.mount}:/opt/Xilinx:ro',
                *mounts,
                self.image, 'sh', '-ec',
                'umask 077; ulimit -c 0; ' + (f'ulimit -f {self.file_size_mib * 2048}; ' if self.file_size_mib is not None else '') +
                'export HOME=/tmp; ' +
                (f'exec timeout -k 10 {self.batch_seconds} "$@"' if self.batch_seconds is not None else 'exec "$@"'),
                'vivado-batch']

    def batch(self, name, *, workdir=None, stage=None, checkpoint=None):
        checkpoint_mount = (['-v', f'{self.build/"routed.dcp"}:/accepted.dcp:ro']
                            if name == 'bitstream' else [])
        if stage == "route":
            if checkpoint is None:
                raise ValueError("route requires a verified synthesis checkpoint")
            checkpoint_mount = ["-v", f"{checkpoint}:/synthesized.dcp:ro"]
        container_name = f'abc-vivado-{self.build.name}-{stage or name}'
        workspace = self.staged if workdir is None else workdir
        if self.bounded:
            from bounded_podman import BoundedWorkspace
            scratch = BoundedWorkspace(workspace, container_name)
            mounts = scratch.mounts('/work')
        else:
            mounts = ['-v', f'{workspace}:/work:rw']
        argv = self.container_prefix(container_name, *mounts, *checkpoint_mount)
        argv += ['env', 'LC_ALL=en_US.UTF-8', 'LD_PRELOAD=/usr/lib/x86_64-linux-gnu/libudev.so.1',
                VIVADO, '-mode', 'batch', '-source', f'{name}.tcl',
                '-log', f'{name}.log', '-journal', f'{name}.jou']
        if name == 'bitstream':
            argv.extend(['-tclargs', '/accepted.dcp'])
        if stage is not None:
            argv.extend(['-tclargs', stage])
        log = self.build/((stage or name)+'-podman.log')
        if self.bounded:
            return self.run_bounded(argv, log, scratch, container_name)
        return self.run_container(argv, log, container_name)

    def run_bounded(self, argv, log, workspace, name):
        from bounded_podman import run_bounded
        return run_bounded(argv, log, workspace, name, self.reservation, self.podman_volumes,
                           seconds=None if self.batch_seconds is None else self.batch_seconds + 30)

    def run_container(self, argv, log, container_name):
        try:
            return self.run(argv, log)
        except BaseException:
            remove_container(container_name)
            raise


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


def check_profile(recipe, part):
    if part != 'xc7a35tcpg236-1' or recipe.board != 'basys3':
        raise ValueError('Vivado board builds currently support Basys 3 xc7a35tcpg236-1')
    if dict(recipe.acceptance.clocks) != {'board': 100.0}:
        raise ValueError('Vivado board builds require the single 100 MHz board clock contract')
    if recipe.id != 'examples/blink-vivado' and not recipe.implementation.verify:
        raise ValueError('Vivado requires the Blink or Pypeline parity implementation profile')
    if recipe.id == 'examples/blink-vivado' and recipe.implementation.synthesis != 'explicit-registers':
        raise ValueError('Vivado Blink uses its existing explicit-register implementation')
