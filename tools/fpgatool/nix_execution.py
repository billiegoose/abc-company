"""Host admission and execution for already evaluated Linux Nix derivations.

The cooperative capacity owner supplies the complete host inventory; this adapter
never provisions a store, evaluates a mutable flake, or runs garbage collection.
"""
import argparse
import hashlib
import json
import os
import plistlib
from pathlib import Path, PurePosixPath
import re
import shutil
import signal
import subprocess
import time
import uuid

from bounded_podman import CONSOLE_BYTES, GUEST_STATE_BYTES, machine, monitor_bounded_command
from storage_policy import (Capacity, admission_failure, build_reservation,
                            nix_execution_marker, read_capacity_owner,
                            require_no_unresolved_nix)
from vivado_backend import podman_storage, remove_container

ROOT = Path(__file__).resolve().parents[2]
VOLUME = 'fpgatool-nix'
ROOTS = '/nix/var/nix/gcroots/abc-company'
# Budget for bounded transcript, manifest, container metadata and shutdown.
MARGIN = 8 * CONSOLE_BYTES + GUEST_STATE_BYTES
# Cooperative host guard: keep this additional headroom inside the lease
# for guest metadata, writeback, APFS allocation churn and termination.
# This is not a filesystem-enforced limit on host writes.
BACKING_MARGIN = 2 * 1024**3
WRITE_MARGIN = BACKING_MARGIN + MARGIN
STORE_PATH = re.compile(r'/nix/store/[0-9abcdfghijklmnpqrsvwxyz]{32}-[A-Za-z0-9+._?=-]+')
NIX = ['nix', '--extra-experimental-features', 'nix-command flakes', '--store', 'local',
       '--offline', '--option', 'builders', '', '--option', 'substitute', 'false',
       '--option', 'max-jobs', '1', '--option', 'cores', '2', '--option', 'min-free', '0',
       '--option', 'max-free', '0']
READONLY_NIX = ['nix', '--extra-experimental-features',
                'nix-command read-only-local-store', '--store', 'local?read-only=true',
                '--offline', '--option', 'substitute', 'false', '--option', 'max-jobs', '0',
                '--option', 'builders', '']


def store_path(value):
    if not isinstance(value, str) or len(value) > 255 or not STORE_PATH.fullmatch(value):
        raise ValueError('expected an exact Nix store path')
    return value


def allocated(path):
    return path.stat().st_blocks * 512


def podman_json(*args):
    return json.loads(subprocess.check_output(['podman', *args], text=True, timeout=15))


def verify_machine_connection():
    # machine ssh and the remote Podman API must describe the same machine.
    if any(os.environ.get(key) for key in ('CONTAINER_HOST', 'CONTAINER_CONNECTION',
                                           'CONTAINER_SSHKEY')):
        raise ValueError('explicit Podman connection override is not supported')
    info = podman_json('machine', 'inspect', '--format', '{{json .}}')
    connections = podman_json('system', 'connection', 'list', '--format', 'json')
    defaults = [entry for entry in connections if entry.get('Default') is True]
    ssh = info['SSHConfig']
    if (info.get('State') != 'running' or info.get('Rootful') is not False
            or len(defaults) != 1 or defaults[0].get('IsMachine') is not True
            or defaults[0].get('Name') != info['Name']
            or not defaults[0].get('URI', '').startswith(
                f"ssh://{ssh['RemoteUsername']}@127.0.0.1:{ssh['Port']}/run/user/")):
        raise ValueError('Podman API is not the running rootless local machine')


def provisioned_store():
    from fpgatool import lock_config
    verify_machine_connection()
    image = lock_config()['container']['nix_image']
    subprocess.run(['podman', 'image', 'exists', image], check=True, timeout=15)
    volume, = podman_json('volume', 'inspect', VOLUME)
    mount = PurePosixPath(volume['Mountpoint'])
    graph = PurePosixPath(podman_json('info', '--format', '{{json .Store}}')['graphRoot'])
    if (volume['Name'] != VOLUME or volume['Driver'] != 'local' or volume.get('Options')
            or not graph.is_absolute() or mount != graph/'volumes'/VOLUME/'_data'):
        raise ValueError('cannot establish shared Nix volume within Podman backing allocation')
    actual_mount = machine('findmnt', '-T', str(mount), '-n', '-o', 'TARGET,FSTYPE',
                           capture_output=True).stdout.split()
    if actual_mount != ['/var', 'xfs']:
        raise ValueError('shared Nix volume is not inside the provisioned guest filesystem')
    swaps = machine('cat', '/proc/swaps', capture_output=True).stdout.splitlines()
    if len(swaps) != 1 or swaps[0].split() != ['Filename', 'Type', 'Size', 'Used', 'Priority']:
        raise ValueError('guest swap must be disabled for bounded tmpfs scratch')
    return image, str(mount)


def guest_available(mount):
    rows = machine('df', '-B1', '--output=avail', '--', mount, capture_output=True).stdout.splitlines()
    if len(rows) != 2 or not rows[1].strip().isdecimal():
        raise ValueError('cannot measure guest Nix storage availability')
    return int(rows[1])


def snapshot_free(backing):
    try:
        rows = subprocess.check_output(['df', '-P', str(backing)], text=True, timeout=15).splitlines()
        if len(rows) != 2:
            return False
        source = rows[1].split()[0]
        if not re.fullmatch(r'/dev/disk[0-9]+s[0-9]+', source):
            return False
        info = plistlib.loads(subprocess.check_output(['diskutil', 'info', '-plist', source], timeout=15))
        device = info.get('DeviceIdentifier')
        if not isinstance(device, str) or not re.fullmatch(r'disk[0-9]+s[0-9]+', device):
            return False
        snapshots = plistlib.loads(subprocess.check_output(
            ['diskutil', 'apfs', 'listSnapshots', device, '-plist'], timeout=15))
        return snapshots.get('Snapshots') == []
    except (OSError, subprocess.SubprocessError, ValueError, plistlib.InvalidFileException):
        return False


def quota_row(report, project):
    rows = [line.split() for line in report.splitlines() if line.split()[:1] == [f'#{project}']]
    if len(rows) != 1 or len(rows[0]) < 4 or not all(n.isdecimal() for n in rows[0][1:4]):
        raise ValueError('missing or ambiguous Nix project quota')
    used, soft, hard = map(int, rows[0][1:4])
    if not hard or used > hard or (soft and soft > hard):
        raise ValueError('Nix project quota has no usable hard limit')
    return used, hard


def require_guest_quota(mount):
    """Verify a pre-provisioned, enforced XFS project quota; never assign one."""
    def query(*args):
        return machine(*args, capture_output=True, timeout=60).stdout
    fs = query('findmnt', '-T', mount, '-n', '-o', 'TARGET,FSTYPE,OPTIONS').split()
    if len(fs) != 3 or fs[0] != '/var' or fs[1] != 'xfs' or 'prjquota' not in fs[2].split(','):
        raise ValueError('Nix store does not have the supported project quota filesystem')
    if query('readlink', '-f', '--', mount).strip() != mount:
        raise ValueError('Nix volume is not its canonical guest path')
    stat = query('sudo', '-n', 'xfs_io', '-c', 'stat', mount)
    projects = re.findall(r'^fsxattr\.projid = ([0-9]+)$', stat, re.M)
    if len(projects) != 1 or int(projects[0]) == 0:
        raise ValueError('shared Nix store has no dedicated project quota')
    project = int(projects[0])
    def quota(command):
        return query('sudo', '-n', 'xfs_quota', '-x', '-c', command, '/var')
    state = quota('state -p')
    if not re.search(r'^\s*Accounting: ON\s*$', state, re.M) or not re.search(r'^\s*Enforcement: ON\s*$', state, re.M):
        raise ValueError('Nix project quota accounting/enforcement disabled')
    # xfs_quota project -c emits a header plus discrepancies (if any).
    # Require a clean tree report; reject unfamiliar output as unverified.
    tree = quota(f'project -c -p {mount} {project}')
    lines = [line.strip() for line in tree.splitlines() if line.strip()]
    header = f'Checking project {project} (path {mount})...'
    footer = f'Processed 1 (/etc/projects and cmdline) paths for project {project} with recursion depth infinite (-1).'
    if lines not in ([], [header], [header, footer]):
        raise ValueError('Nix project quota tree coverage unverified')
    blocks = quota_row(quota('report -p -b -n -N'), project)
    inodes = quota_row(quota('report -p -i -n -N'), project)
    return {'project': project, 'used_bytes': blocks[0]*1024, 'hard_bytes': blocks[1]*1024,
            'used_inodes': inodes[0], 'hard_inodes': inodes[1]}


class Admission:
    """Bind the complete inventory and conservative operation bound to one lease."""
    def __init__(self, workspace, owner, peak):
        if type(peak) is not int or peak < MARGIN:
            raise ValueError('peak must include the diagnostic and shutdown margin')
        if not isinstance(owner, str):
            raise ValueError('explicit capacity owner digest required')
        self.reservation = build_reservation(workspace, owner)
        content, _ = read_capacity_owner(self.reservation.owner_sha256)
        record = json.loads(content)
        self.config, self.backing = podman_storage()
        self.baseline = record.get('podman_backing_bytes')
        self.retained = record.get('retained_and_cache_bytes')
        self.protected = record.get('protected_bytes')
        self.durable = record.get('additional_retained_bytes')
        if (record.get('accounting_complete') is not True
                or record.get('podman_backing_path') != str(self.backing)
                or record.get('podman_includes_guest_nix') is not True
                or any(type(n) is not int or n < 0 for n in
                       (self.baseline, self.retained, self.protected, self.durable))
                or self.baseline > self.retained or self.durable > self.reservation.peak_bytes):
            raise ValueError('incomplete shared storage inventory in capacity lease')
        # Validate the entire original admission, not merely the requested
        # slice of a malformed or already over-budget lease.
        failure = admission_failure(Capacity(
            self.protected, self.retained, self.reservation.host_available_bytes,
            self.reservation.peak_bytes, self.durable, True, True))
        if failure:
            raise ValueError(failure)
        self.peak = peak
        self.home = Path.home()
        self.workspace = workspace
        self.observed_growth = 0
        self.operation_growth = 0
        self.initial = None
        self.write_margin = MARGIN
        stat = self.backing.stat()
        self.backing_identity = (stat.st_dev, stat.st_ino, stat.st_size)
        self.backing_size = stat.st_size
        for path in (workspace, self.config):
            if path.stat().st_dev != self.home.stat().st_dev:
                raise ValueError('unaccounted host backing filesystem')
        self.external_backing = stat.st_dev != self.home.stat().st_dev
        self.external_initial_free = (shutil.disk_usage(self.backing).free
                                      if self.external_backing else None)
        self.check(peak)

    def begin(self):
        sample = self.check(self.peak)
        self.initial = (sample['host_available_bytes'], sample['podman_backing_bytes'],
                        sample.get('external_available_bytes'))

    def check(self, required=None):
        required = self.write_margin if required is None else max(required, self.write_margin)
        read_capacity_owner(self.reservation.owner_sha256)
        free = shutil.disk_usage(self.home).free
        backing = allocated(self.backing)
        stat = self.backing.stat()
        if (stat.st_dev, stat.st_ino, stat.st_size) != self.backing_identity:
            raise ValueError('Podman backing identity changed during admission')
        # Host free-space loss already includes guest backing growth; adding
        # the two would charge that same storage twice. Neither a temporary
        # fall in allocation nor an unrelated increase in free space credits
        # reclamation. Keep a separate operation high-water mark relative to
        # its own starting sample, not a difference of lease high-water marks.
        host_loss = max(0, self.reservation.host_available_bytes-free)
        external_free = None
        if self.external_backing:
            external_free = shutil.disk_usage(self.backing).free
            if external_free-required < self.reservation.minimum_free_bytes:
                raise ValueError('external backing free-space reserve would be breached')
            external_loss = max(0, backing-self.baseline,
                                self.external_initial_free-external_free)
            growth = max(self.observed_growth, host_loss+external_loss)
        else:
            growth = max(self.observed_growth, backing-self.baseline, host_loss)
        self.observed_growth = growth
        if self.initial is not None:
            start_free, start_backing, start_external = self.initial
            if self.external_backing:
                operation_loss = (max(0, start_free-free) +
                                  max(0, backing-start_backing, start_external-external_free))
            else:
                operation_loss = max(start_free-free, backing-start_backing)
            self.operation_growth = max(self.operation_growth, operation_loss)
            if self.operation_growth + required > self.peak:
                raise ValueError('operation exceeds its own peak bound')
        if growth + required > min(self.reservation.peak_bytes, self.durable):
            raise ValueError('operation exceeds admitted peak or retained growth')
        failure = admission_failure(Capacity(self.protected, self.retained+growth, free,
                                             required, required, True, True))
        if failure:
            raise ValueError(failure)
        sample = {'host_available_bytes': free, 'podman_backing_bytes': backing,
                  'observed_growth_bytes': growth,
                  'operation_growth_bytes': self.operation_growth}
        if self.external_backing:
            sample['external_available_bytes'] = external_free
        return sample

    def cold_bound(self, mount):
        # Quota limits guest allocation, not total writes or APFS COW churn.
        # Reserve the full remaining quota and a separate host stop margin;
        # monitor actual backing allocation and host free space throughout.
        if self.backing.suffix != '.raw' or self.backing_size <= 0:
            raise ValueError('no established Podman backing format')
        if not snapshot_free(self.backing):
            raise ValueError('host backing snapshots or snapshot state unverified')
        quota = require_guest_quota(mount)
        self.check()
        remaining = quota['hard_bytes'] - quota['used_bytes']
        if remaining <= 0 or quota['hard_inodes'] <= quota['used_inodes']:
            raise ValueError('Nix project quota exhausted')
        if remaining + MARGIN > guest_available('/var'):
            raise ValueError('Nix quota exceeds available guest storage')
        bound = remaining + WRITE_MARGIN
        self.check(bound)
        self.write_margin = WRITE_MARGIN
        return bound, quota

    def finish_writer(self):
        # Called only after verified container termination and guest sync.
        # Retain observed high-water usage; never credit deleted blocks.
        self.write_margin = MARGIN
        try:
            self.check()
        except BaseException:
            self.write_margin = WRITE_MARGIN
            raise


class MonitoredAdmission:
    """Free-space-only admission for ordinary builds; retain guest quota checks."""
    def __init__(self, workspace, guard):
        self.workspace = Path(workspace).resolve()
        self.reservation = guard
        self.home = Path.home()
        self.config, self.backing = podman_storage()
        self.backing_identity = self._identity()
        self.peak = None  # no predicted total operation allocation
        self.initial = None
        self.write_margin = MARGIN
        guard.paths.update((self.config, self.backing))
        self.check()

    def _identity(self):
        stat = self.backing.stat()
        return stat.st_dev, stat.st_ino, stat.st_size

    def begin(self):
        self.initial = self.check()

    def check(self, required=None):
        if self._identity() != self.backing_identity:
            raise ValueError('Podman backing identity changed during build')
        sample = self.reservation.check(max(self.write_margin, required or 0))
        sample['podman_backing_bytes'] = allocated(self.backing)
        sample['external_available_bytes'] = shutil.disk_usage(self.backing).free
        return sample

    def cold_bound(self, mount):
        quota = require_guest_quota(mount)
        if quota['hard_bytes'] <= quota['used_bytes'] or quota['hard_inodes'] <= quota['used_inodes']:
            raise ValueError('Nix project quota exhausted')
        if guest_available('/var') < MARGIN:
            raise ValueError('insufficient guest storage')
        self.write_margin = WRITE_MARGIN
        self.check()
        return WRITE_MARGIN, quota

    def finish_writer(self):
        self.check()
        self.write_margin = MARGIN


def active_admission(workspace):
    from build_guard import current_guard
    guard = current_guard()
    if guard is None:
        raise ValueError('no active build guard')
    return MonitoredAdmission(workspace, guard)


def create_marker(name, attempt, phase):
    marker = nix_execution_marker()
    with marker.open('x') as stream:
        json.dump({'container': name, 'attempt': str(attempt), 'phase': phase}, stream)
        stream.flush()
        os.fsync(stream.fileno())
    return marker


def verify_absent(name):
    result = subprocess.run(['podman', 'container', 'exists', name], timeout=15)
    if result.returncode != 1:
        raise ValueError(f'cannot verify termination of {name}')


def container_command(name, image, seconds, *args, readonly=False, profile="default", stdin=False):
    if profile not in ("default", "raster", "simulation"):
        raise ValueError("unknown Nix execution profile")
    memory = "7g" if profile in ("raster", "simulation") and not readonly else "4g"
    mode = 'ro' if readonly else 'rw'
    return ['podman', 'create', *(['-i'] if stdin else []), '--name', name, '--pull=never', '--network=none',
            '--restart=no', '--pids-limit=512', '--memory='+memory, '--memory-swap='+memory,
            '--security-opt', 'no-new-privileges',
            '--cap-drop', 'SYS_RESOURCE', '--cap-drop', 'SYS_ADMIN', '--timeout', str(seconds), '--init', '--log-driver=none',
            '--read-only', '--read-only-tmpfs=false', '--image-volume=ignore',
            '--tmpfs', '/tmp:rw,size=768m,nosuid,nodev',
            '--tmpfs', '/run:rw,size=16m',
            '--tmpfs', '/dev/shm:rw,size=64m,mode=1777,nosuid,nodev,noexec',
            '--env', 'HOME=/tmp', '--env', 'TMPDIR=/tmp',
            '-v', f'{VOLUME}:/nix:{mode},nocopy', image, *args]


def execute_container(name, image, attempt, phase, check, seconds, *args, readonly=False, after_remove=None, profile="default", input_path=None, log_limit=None, stderr_log=None):
    check()
    marker = create_marker(name, attempt, phase)
    created = False
    try:
        subprocess.run(container_command(name, image, seconds, *args, readonly=readonly, profile=profile, **({"stdin": True} if input_path is not None else {})),
                       check=True, timeout=30, stdout=subprocess.DEVNULL)
        created = True
        check()
        result = monitor_bounded_command(['podman', 'start', '--attach', *(['--interactive'] if input_path is not None else []), name],
                                         attempt/(phase+'.log'), check, seconds=seconds+10,
                                         **({'input_path': input_path} if input_path is not None else {}),
                                         **({'log_limit': log_limit} if log_limit is not None else {}),
                                         **({'stderr_log': stderr_log} if stderr_log is not None else {}))
        result.check_returncode()
    finally:
        # Killing only the Podman client does not terminate the remote builder.
        # A failed removal is itself a failure; do not report success or release
        # the owner's lease. Podman also has an independent guest-side deadline.
        remove_container(name)
        verify_absent(name)
        # A lost create response is ambiguous: the server may still be
        # processing it. Keep the marker even if absence was observed once.
        if created:
            if after_remove is not None:
                after_remove()
            marker.unlink()


PROBE = '''set -eu
nix-store --extra-experimental-features read-only-local-store --store 'local?read-only=true' --query --outputs "$1"
'''
# No arbitrary user argv, remote builders or daemon: every process belongs to
# the single named, independently time-limited container.
PROTECT = '''set -eu
root="$1"; shift
test ! -L /nix/var/nix/gcroots/abc-company
mkdir -p /nix/var/nix/gcroots/abc-company
mkdir "$root"
for output do
    test -e "$output"
    ln -s "$output" "$root/${output##*/}"
done
'''


VERIFY_ROOTS = '''set -eu
root="$1"; shift
for output do
    test "$(readlink "$root/${output##*/}")" = "$output"
    test -e "$output"
done
'''


def output_paths(log):
    paths = [store_path(line) for line in log.read_text().splitlines() if line]
    if (not paths or len(paths) > 256 or len(paths) != len(set(paths))
            or any(path.endswith('.drv') for path in paths)):
        raise ValueError('missing or duplicate Nix output identities')
    return paths


def run_build(workspace, owner, drv, peak, *, seconds=900, protect=False, admission=None, profile="default", prepare=None, live_logs=False):
    if profile not in ("default", "raster", "simulation"):
        raise ValueError("unknown Nix execution profile")
    drv = store_path(drv)
    if not drv.endswith('.drv') or type(seconds) is not int or not 2 <= seconds <= 3600:
        raise ValueError('expected a derivation and a bounded duration (2–3600 seconds)')
    workspace = workspace.resolve(strict=True)
    if admission is None:
        from storage_reclaim import prepare_admission
        owner=prepare_admission(workspace,owner,peak)
        admission = Admission(workspace, owner, peak)
    elif (admission.workspace.resolve() != workspace or admission.reservation.owner_sha256 != owner
          or admission.peak != peak):
        raise ValueError('Nix execution admission identity differs')
    with admission.reservation.lock_scratch():
        require_no_unresolved_nix()
        if admission.initial is None:
            admission.begin()
        else:
            admission.check()
        image, mount = provisioned_store()
        if guest_available('/var') < MARGIN:
            raise ValueError('insufficient guest storage for admitted operation')
        attempt_id = uuid.uuid4().hex
        # Protected evidence is registered by location BEFORE any GC root is
        # created. The shared registry protects this entire namespace, even
        # incomplete attempts. Ordinary attempts remain worktree-local.
        parent = (Path.home()/'.local/share/abc-company/fpga/evidence/nix' if protect
                  else workspace/'tools/fpgatool/build/nix-attempts')
        if parent.resolve() != parent or any(p.is_symlink() for p in parent.parents):
            raise ValueError('unsafe Nix attempt path')
        parent.mkdir(parents=True, exist_ok=True)
        if parent.stat().st_dev != admission.home.stat().st_dev:
            raise ValueError('unaccounted evidence filesystem')
        attempt = parent/attempt_id
        attempt.mkdir()
        name = 'abc-nix-'+attempt_id
        deadline = time.monotonic() + seconds
        record = {'schema': 1, 'retention': 'protected' if protect else 'ordinary', 'attempt_id': attempt_id, 'container_prefix': name,
                  'lease_sha256': admission.reservation.owner_sha256, 'derivation': drv,
                  'image': image, 'volume': VOLUME, 'guest_mount': mount,
                  'workspace': str(workspace), 'peak_bytes': peak, 'profile': profile, 'status': 'running', 'protected_root': None}
        manifest = attempt/'attempt.json'

        def save():
            temp = manifest.with_suffix('.tmp')
            temp.write_text(json.dumps(record, indent=2)+'\n')
            temp.replace(manifest)

        def check():
            record['capacity'] = admission.check()

        def finish_writer():
            # Execute while the durable marker is still held. An uncertain
            # flush or final accounting failure must block another admission.
            try:
                machine('sync', timeout=30)
                if guest_available('/var') < MARGIN:
                    raise ValueError('guest Nix storage reserve threatened')
                admission.finish_writer()
                check()
            except BaseException as exc:
                record['writeback_error'] = f'{type(exc).__name__}: {exc}'
                raise

        def phase(label, *args, readonly=False, input_path=None):
            remaining = int(deadline - time.monotonic())
            if remaining < 1:
                raise ValueError('Nix attempt deadline exceeded before '+label)
            if guest_available('/var') < MARGIN:
                raise ValueError('guest Nix storage reserve threatened')
            check()
            record['phase'] = label
            save()
            execute_container(name+'-'+label, image, attempt, label, check, remaining, *args,
                              readonly=readonly, after_remove=None if readonly else finish_writer,
                              **({"profile": profile} if profile != "default" else {}),
                              **({"input_path": input_path} if input_path is not None else {}))

        save()
        try:
            if prepare is not None:
                prepare(phase, admission, attempt, image, mount, record)
            phase('outputs', 'sh', '-ec', PROBE, 'probe', drv, readonly=True)
            outputs = output_paths(attempt/'outputs.log')
            record['outputs'] = outputs
            # The probe returns 0 for a complete registered closure and 1 for
            # missing paths. It never invokes evaluation or realization.
            probe = 'if "$@" >/dev/null 2>&1; then echo warm; else echo cold; fi'
            phase('cache', 'sh', '-ec', probe, 'probe', *READONLY_NIX,
                  'path-info', '--recursive', *outputs, readonly=True)
            cache = (attempt/'cache.log').read_text().strip()
            if cache not in ('warm', 'cold'):
                raise ValueError('invalid cache probe result')
            record['cache'] = cache
            if cache == 'cold':
                # The fixed command emits build progress to stderr and leaves
                # result identities to the independent path-info verification.
                bound, quota = admission.cold_bound(mount)
                if profile in ('raster', 'simulation'):
                    # Large native artifacts and temporary copies must fit in
                    # the existing quota, not an unaccounted writable mount.
                    store_gib = 8 if profile == 'raster' else 2
                    if quota['hard_bytes'] - quota['used_bytes'] < store_gib * 1024**3:
                        raise ValueError(f'{profile} profile requires at least {store_gib} GiB remaining enforced guest quota')
                    meminfo = machine('cat', '/proc/meminfo', capture_output=True).stdout
                    available = re.search(r'^MemAvailable:\s+(\d+) kB$', meminfo, re.M)
                    if not available or int(available[1])*1024 < 7*1024**3:
                        raise ValueError(f'{profile} profile requires at least 7 GiB available guest memory')
                record.update(cold_admission_bytes=bound, guest_quota=quota)
                admission.check(bound)
                phase('build', *NIX, *(['--print-build-logs'] if live_logs else []), *(['--option', 'build-dir', '/nix/var/nix/builds'] if profile == 'raster' else []), 'build', '--no-link', drv+'^*')
            phase('closure', *READONLY_NIX, 'path-info', '--recursive', '--json', '--json-format', '1', drv, *outputs,
                  readonly=True)
            closure = json.loads((attempt/'closure.log').read_text())
            if not isinstance(closure, dict) or not set([drv, *outputs]) <= set(closure):
                raise ValueError('incomplete realized closure evidence')
            for path, info in closure.items():
                store_path(path)
                if (not isinstance(info, dict) or not isinstance(info.get('references'), list)
                        or not isinstance(info.get('narHash'), str) or not info['narHash']
                        or type(info.get('narSize')) is not int or info['narSize'] <= 0):
                    raise ValueError('invalid realized closure identity evidence')
                for reference in info['references']:
                    if store_path(reference) not in closure:
                        raise ValueError('incomplete realized closure reference evidence')
            record['closure_paths'] = sorted(closure)
            record['closure_sha256'] = hashlib.sha256((attempt/'closure.log').read_bytes()).hexdigest()
            if protect:
                root = ROOTS+'/'+attempt_id
                record['protected_root'] = root
                record['root_paths'] = [drv, *outputs]
                save()  # keep the identity even if only some roots are created
                # Fixed bounded metadata writes, not realization. Still reserve
                # host stop margin and verify guest quota before writing.
                if admission.write_margin != WRITE_MARGIN:
                    _, root_quota = admission.cold_bound(mount)
                    record['root_quota'] = root_quota
                phase('protect', 'sh', '-ec', PROTECT, 'protect', root, drv, *outputs)
                phase('verify-roots', 'sh', '-ec', VERIFY_ROOTS, 'verify', root, drv, *outputs, readonly=True)
            check()
            record['status'] = 'passed'
            record['cleanup'] = 'verified-absent'
        except BaseException as exc:
            record['cleanup'] = 'unresolved' if nix_execution_marker().exists() else 'verified-absent'
            record.update(status='interrupted' if isinstance(exc, KeyboardInterrupt) else 'failed',
                          error=f'{type(exc).__name__}: {exc}')
            raise
        finally:
            save()
    return attempt


def ordinary_store_candidates(proposed, gc_dead):
    """Filter a read-only candidate inventory; never grant deletion authority.

    gc_dead must come from the complete current store's GC reachability
    inventory under the shared lease. Protected manifests supplement it (e.g.
    a partially registered root). Incomplete or damaged evidence holds all
    candidates, rather than treating an absent root as consent to eviction.
    """
    proposed = {store_path(path) for path in proposed}
    dead = {store_path(path) for path in gc_dead}
    held = set()
    require_no_unresolved_nix()
    root = Path.home()/'.local/share/abc-company/fpga/evidence/nix'
    if root.resolve() != root:
        raise ValueError('unsafe protected Nix evidence namespace')
    for attempt in (root.iterdir() if root.exists() else ()):
        if attempt.is_symlink() or not attempt.is_dir():
            raise ValueError('protected Nix evidence unresolved; ordinary eviction denied')
        try:
            if any((attempt/name).is_symlink() for name in ('attempt.json', 'closure.log')):
                raise ValueError('unsafe protected evidence')
            record = json.loads((attempt/'attempt.json').read_text())
            closure = (attempt/'closure.log').read_bytes()
            if (record['retention'] != 'protected' or record['status'] != 'passed'
                    or not record['protected_root']
                    or hashlib.sha256(closure).hexdigest() != record['closure_sha256']):
                raise ValueError('incomplete protected Nix evidence')
            paths = {store_path(path) for path in json.loads(closure)}
            if (paths != set(record['closure_paths'])
                    or not set(record['root_paths']) <= paths
                    or record['derivation'] not in paths):
                raise ValueError('inconsistent protected Nix evidence')
            held.update(paths)
        except (OSError, KeyError, TypeError, ValueError) as exc:
            raise ValueError('protected Nix evidence unresolved; ordinary eviction denied') from exc
    return sorted((proposed & dead) - held)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('derivation')
    parser.add_argument('--capacity-owner-sha256', required=True)
    parser.add_argument('--peak-bytes', required=True, type=int)
    parser.add_argument('--seconds', type=int, default=900)
    parser.add_argument('--protect', action='store_true')
    parser.add_argument('--profile', choices=('default', 'raster', 'simulation'), default='default')
    args = parser.parse_args()
    def interrupt(signum, frame):
        raise KeyboardInterrupt(f'signal {signum}')
    signal.signal(signal.SIGTERM, interrupt)
    try:
        print(run_build(ROOT, args.capacity_owner_sha256, args.derivation,
                        args.peak_bytes, seconds=args.seconds, protect=args.protect, profile=args.profile))
    except (OSError, ValueError, subprocess.SubprocessError, KeyboardInterrupt) as exc:
        parser.exit(1, f'Nix execution failed: {exc}\n')


if __name__ == '__main__':
    main()
