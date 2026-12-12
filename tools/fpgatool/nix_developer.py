"""Offline, capacity-admitted developer builds of local Linux flake outputs."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import fcntl
import json
import os
from pathlib import Path
import platform
import re
import shutil
import signal
import subprocess
import sys
import uuid
from contextlib import contextmanager, nullcontext

import nix_execution as nx
from bounded_podman import monitor_bounded_command
from storage_policy import (capacity_lease_path,
                            load_policy, read_capacity_owner, require_no_unresolved_nix)
from storage_reclaim import atomic, prepare_admission

ROOT = Path(__file__).resolve().parents[2]
GB = 10**9
DEFAULT_PEAK = 12 * GB
ADMISSION_CUSHION = 256 * 1024**2
TRANSFER_LIMIT = 256 * 1024**2
EXPORT_LIMIT = 256 * 1024**2
SOURCE_LIMIT = 256 * 1024**2
HOST_NIX = ['nix', '--extra-experimental-features', 'nix-command flakes',
            '--offline', '--option', 'substitute', 'false', '--option', 'builders', '',
            '--option', 'max-jobs', '0', '--option', 'eval-cache', 'false',
            '--option', 'allow-import-from-derivation', 'false',
            '--option', 'flake-registry', '', '--option', 'accept-flake-config', 'false']
SMALL = {'.#packages.x86_64-linux.examples--blink--elaborate',
         '.#packages.x86_64-linux.examples--blink--elaborate-explicit',
         '.#checks.x86_64-linux.blink-elaboration'}
INSTALLABLE = re.compile(r'\.#(?:packages|checks)\.x86_64-linux\.[A-Za-z0-9_-]+')


def validate_installable(value):
    if not INSTALLABLE.fullmatch(value):
        raise ValueError('expected one local .#packages.x86_64-linux.NAME or .#checks.x86_64-linux.NAME')
    return value


def command_output(argv, *, cwd=None, timeout=30):
    return subprocess.check_output(argv, cwd=cwd, text=True, timeout=timeout)


def volume_device(path):
    rows = command_output(['df', '-P', str(path)]).splitlines()
    if len(rows) != 2 or not re.fullmatch(r'/dev/disk[0-9]+s[0-9]+', rows[1].split()[0]):
        raise ValueError(f'cannot identify APFS volume for {path}')
    return rows[1].split()[0]


def volume_info(path):
    import plistlib
    info = plistlib.loads(subprocess.check_output(['diskutil', 'info', '-plist', volume_device(path)], timeout=15))
    container = info.get('APFSContainerReference')
    if not isinstance(container, str) or not re.fullmatch(r'disk[0-9]+', container):
        raise ValueError(f'cannot establish APFS allocation pool for {path}')
    usage = shutil.disk_usage(path)
    return container, usage


def inventory(workspace, backing):
    """Conservative pool-level accounting: charge *all* used bytes as held.

    APFS shares physical blocks between volumes; use total minus available once
    per container, rather than adding volume-local du values or ignoring unknowns.
    This intentionally overcharges unrelated and unclassified allocations.
    """
    home = Path.home()
    roots = [home, workspace, Path('/nix/store'), backing]
    raw = command_output(['git', 'worktree', 'list', '--porcelain', '-z'], cwd=workspace)
    worktrees = [Path(entry[9:]) for entry in raw.split('\0') if entry.startswith('worktree ')]
    if not worktrees or workspace not in worktrees:
        raise ValueError('cannot inventory registered worktrees')
    roots.extend(worktrees)
    roots.extend(p for p in (home/'.local/share/abc-company', home/'.local/share/containers',
                             home/'.cache/nix', home/'.config/containers') if p.exists())
    pools = {}
    locations = {}
    # All mounted APFS volumes are accounted for; unknown data on each pool
    # remains held, including vendor VMs, caches, clones and protected evidence.
    devices = {}
    for path in roots:
        device = path.stat().st_dev
        if device not in devices:
            devices[device] = volume_info(path)
        pool, usage = devices[device]
        locations[str(path)] = pool
        pools[pool] = max(pools.get(pool, 0), usage.total - usage.free)
    if locations[str(Path('/nix/store'))] != locations[str(home)]:
        raise ValueError('host Nix store is not in the admitted internal APFS pool')
    if any(locations[str(p)] != locations[str(home)] for p in worktrees):
        raise ValueError('worktree on an unadmitted allocation pool')
    retained = sum(pools.values())
    allocation = nx.allocated(backing)
    if allocation > retained:
        raise ValueError('backing allocation exceeds pool inventory')
    return {'accounting_complete': True, 'retained_and_cache_bytes': retained,
            'protected_bytes': retained, 'podman_includes_guest_nix': True,
            'podman_backing_path': str(backing), 'podman_backing_bytes': allocation,
            'inventory': {'basis': 'whole APFS allocation pools; all unknowns held',
                          'pools_used_upper_bound': pools, 'locations': locations}}


@contextmanager
def lease(workspace, peak):
    root = capacity_lease_path()
    root.parent.mkdir(parents=True, exist_ok=True)
    require_no_unresolved_nix()
    try:
        root.mkdir()
    except FileExistsError as exc:
        raise ValueError(f'shared capacity lease is already held: {root}') from exc
    token = uuid.uuid4().hex
    identity = (root.stat().st_dev, root.stat().st_ino)
    owner = root/'owner.txt'
    state = {'token': token, 'decision': 'maintenance-only', 'workspace': str(workspace),
             'pid': os.getpid(), 'acquired_utc': datetime.now(timezone.utc).isoformat(),
             'purpose': 'offline interactive Linux Nix development; no hardware',
             'release_condition': 'all commands terminated and storage reconciled',
             'peak_bytes': peak, 'additional_retained_bytes': peak}
    digest = None
    release = {}
    backing = None
    outcome = "failed"
    try:
        atomic(owner, state)
        _, digest = read_capacity_owner()
        config, backing = nx.podman_storage()
        state.update(inventory(workspace, backing))
        state['host_available_bytes'] = shutil.disk_usage(Path.home()).free
        state['external_available_bytes'] = shutil.disk_usage(backing).free
        atomic(owner, state)
        _, digest = read_capacity_owner()
        yield release, digest, backing
        outcome = "complete"
    finally:
        # Hold the same scratch inode while proving identity, reconciling actual
        # allocation and releasing. No deletion of someone else's owner.
        with root.with_suffix('.scratch.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            require_no_unresolved_nix()
            if root.is_symlink() or (root.stat().st_dev, root.stat().st_ino) != identity:
                raise ValueError('capacity lease directory changed; refusing release')
            content, current = read_capacity_owner(release.get('digest', digest))
            actual = json.loads(content)
            if actual.get('token') != token or actual.get('workspace') != str(workspace):
                raise ValueError('capacity ownership changed; refusing release')
            final = {'schema': 1, 'status': outcome, 'owner_sha256': current,
                     'owner': actual, 'released_utc': datetime.now(timezone.utc).isoformat(),
                     'host_available_bytes': shutil.disk_usage(Path.home()).free}
            if backing is not None:
                _, current_backing = nx.podman_storage()
                if current_backing != backing:
                    raise ValueError('backing changed; refusing release')
                final.update(podman_backing_bytes=nx.allocated(backing),
                             external_available_bytes=shutil.disk_usage(backing).free)
            receipts = root.parent/'developer-reconciliation'
            receipts.mkdir(exist_ok=True)
            atomic(receipts/(token+'.json'), final)
            read_capacity_owner(current)
            owner.unlink()
            root.rmdir()


def host_command(argv, attempt, label, admission, *, limit=nx.CONSOLE_BYTES, seconds=120, input_path=None, keep_group_on_success=False):
    log = attempt/(label+'.log')
    monitor_bounded_command(argv, log, admission.check, seconds=seconds,
                            log_limit=limit, process_group=True,
                            stderr_log=attempt/(label+'.stderr.log'), input_path=input_path,
                            keep_group_on_success=keep_group_on_success).check_returncode()
    return log


def start_machine(admission, attempt):
    info = nx.podman_json('machine', 'inspect', '--format', '{{json .}}')
    if info.get('State') == 'running':
        return
    if info.get('State') != 'stopped' or info.get('Rootful') is not False:
        raise ValueError('existing rootless Podman machine is not stopped or running')
    admission.check(nx.WRITE_MARGIN)
    marker = nx.create_marker(info['Name'], attempt, 'machine-start')
    host_command(['podman', 'machine', 'start', info['Name']], attempt, 'machine-start', admission, keep_group_on_success=True)
    nx.verify_machine_connection()
    nx.machine('sync', timeout=30)
    admission.check()
    marker.unlink()


def check_pinned_inputs(workspace):
    lock = json.loads((workspace/'flake.lock').read_text())
    for name, node in lock['nodes'].items():
        locked = node.get('locked', {})
        if name == 'root':
            continue
        if locked.get('type') == 'path':
            path = Path(locked.get('path', ''))
            if path.is_absolute() or not (workspace/path).resolve().is_relative_to(workspace):
                raise ValueError(f'flake input {name} escapes the tracked source')
            continue
        nar = locked.get('narHash')
        if not isinstance(nar, str):
            raise ValueError(f'flake input {name} has no locked NAR identity')
        path = command_output(['nix-store', '--print-fixed-path', '--recursive', 'sha256', nar, 'source']).strip()
        invalid = command_output(['nix-store', '--check-validity', '--print-invalid', nx.store_path(path)])
        if invalid.strip():
            raise ValueError(f'pinned flake input {name} unavailable; provision separately')


def check_source_bound(workspace):
    listing = subprocess.check_output(['git', '-C', str(workspace), 'ls-files', '-z'], timeout=30)
    files = set(listing.split(b'\0')) - {b''}
    if len(files) > 20000 or len(listing) > 4*1024**2:
        raise ValueError('tracked source listing exceeds developer bound')
    total = 0
    for name in files:
        path = workspace/os.fsdecode(name)
        if not path.is_relative_to(workspace) or not path.parent.resolve().is_relative_to(workspace):
            raise ValueError('tracked source escapes worktree')
        if not path.exists() and not path.is_symlink():
            continue  # dirty tracked deletion
        if path.is_dir() and not path.is_symlink():
            raise ValueError('submodule or directory source is not supported')
        total += path.lstat().st_size + 4096
        if total > SOURCE_LIMIT:
            raise ValueError('tracked source exceeds developer snapshot bound')


def evaluate(workspace, installable, attempt, admission, *, apply=None):
    check_source_bound(workspace)
    check_pinned_inputs(workspace)
    # Nix's Git flake snapshot includes current tracked modifications, not HEAD
    # or untracked build products. Freeze that exact immutable source first.
    prefix = ['/usr/bin/sandbox-exec', '-p', '(version 1)(allow default)(deny network-outbound (remote ip "*:*"))', *HOST_NIX]
    marker = nx.create_marker('host-nix-evaluation', attempt, 'host-evaluation')
    try:
        meta = json.loads(host_command([*prefix, 'flake', 'metadata', '--json', '--no-update-lock-file',
                                        '--no-write-lock-file', str(workspace)], attempt, 'source', admission).read_text())
        source = nx.store_path(meta['path'])
        check_pinned_inputs(Path(source))
        attr = installable[2:]
        log = host_command([*prefix, 'eval', '--raw', '--no-update-lock-file', '--no-write-lock-file',
                            f'path:{source}#{attr}' + ('' if apply else '.drvPath'),
                            *(['--impure', '--apply', apply.replace('"@SOURCE@"', json.dumps(source))] if apply else [])], attempt, 'evaluate', admission)
        drv = nx.store_path(log.read_text().strip())
        if not drv.endswith('.drv'):
            raise ValueError('expected evaluated derivation')
        marker.unlink()
        return source, drv
    except subprocess.CalledProcessError:
        # A normal nonzero Nix exit is not an interrupted daemon request.
        marker.unlink()
        raise


def prepare_transfer(phase, admission, attempt, image, mount, record):
    drv = record['derivation']
    print(f'Execution logs: {attempt}', flush=True)
    graph = host_command(['nix-store', '--query', '--requisites', drv], attempt, 'host-input-closure', admission, seconds=60)
    paths = sorted(set(nx.store_path(p) for p in graph.read_text().splitlines()))
    if drv not in paths or len(paths) > 20000:
        raise ValueError('invalid or oversized derivation input closure')
    listing = attempt/'input-paths.txt'
    listing.write_text('\n'.join(paths)+'\n')
    phase('missing', 'sh', '-ec', 'xargs -n 128 nix-store --extra-experimental-features read-only-local-store --store "local?read-only=true" --check-validity --print-invalid', readonly=True, input_path=listing)
    missing = sorted(set(nx.store_path(p) for p in (attempt/'missing.log').read_text().splitlines() if p))
    if not set(missing) <= set(paths):
        raise ValueError('guest returned unexpected missing paths')
    record['transfer'] = {'input_paths': len(paths), 'missing_paths': missing, 'export_bytes': 0}
    if not missing:
        return
    # The registered NAR sizes bound the native export stream, with generous
    # per-object framing overhead. Refuse larger transfers, never substitute.
    sizes = []
    for start in range(0, len(missing), 128):
        sizes.extend(int(s) for s in command_output(['nix-store', '--query', '--size', *missing[start:start+128]], timeout=30).splitlines())
    bound = sum(sizes) + len(missing)*65536 + 65536
    if len(sizes) != len(missing) or bound > TRANSFER_LIMIT:
        raise ValueError('missing exact inputs exceed bounded transfer limit; provision separately')
    quota_bound, _ = admission.cold_bound(mount)
    admission.check(quota_bound + bound)
    # Native export sorts the supplied paths in dependency order. No shell
    # interpolation of installables, no user-controlled guest command line.
    if sum(map(len, missing)) > 100000:
        raise ValueError('missing input list exceeds bounded command length')
    export = host_command(['nix-store', '--export', *missing], attempt, 'transfer-export', admission, limit=bound, seconds=120)
    with export.open('rb') as stream:
        record['transfer'].update(export_bytes=export.stat().st_size, export_sha256=hashlib.file_digest(stream, 'sha256').hexdigest())
    try:
        phase('import', 'nix-store', '--store', 'local', '--import', input_path=export)
    finally:
        export.unlink()
    phase('verify-inputs', 'sh', '-ec', 'xargs -n 128 nix-store --extra-experimental-features read-only-local-store --store "local?read-only=true" --check-validity --print-invalid', readonly=True, input_path=listing)
    if (attempt/'verify-inputs.log').read_text().strip():
        raise ValueError('guest import did not register the complete exact input closure')


def export_outputs(directory, execution, record, admission):
    """Materialize only selected output NARs, never their dependency closure."""
    closure = json.loads((execution/'closure.log').read_text())
    result = {}
    with admission.reservation.lock_scratch():
        image, mount = nx.provisioned_store()
        if mount != record['guest_mount'] or image != record['image']:
            raise ValueError('output export store differs from realization')
        for index, output in enumerate(record['outputs']):
            nx.store_path(output)
            info = closure[output]
            size = info['narSize']
            if size > EXPORT_LIMIT:
                raise ValueError('selected output exceeds host export limit; rerun with --no-export')
            guest_path = mount+'/store/'+Path(output).name
            import shlex
            count = int(nx.machine('bash', '-o', 'pipefail', '-ec', 'find '+shlex.quote(guest_path)+' -printf x | wc -c', capture_output=True, timeout=30).stdout.strip())
            if not 1 <= count <= 20000:
                raise ValueError('selected output exceeds host file-count limit; use --no-export')
            # Account for the transient NAR, restored payload and per-entry
            # filesystem overhead. Never follow symlinks into dependencies.
            bound = 2*size + count*65536 + nx.MARGIN
            admission.check(bound)
            label = 'output-'+str(index)
            archive = directory/(label+'.log')
            destination = directory/Path(output).name
            nx.execute_container(record['container_prefix']+'-export-'+str(index), image, directory,
                                 label, admission.check, 120, 'nix-store', '--dump', output,
                                 readonly=True, log_limit=size, stderr_log=directory/(label+'.stderr.log'))
            try:
                with archive.open('rb') as stream:
                    digest = 'sha256-'+base64.b64encode(hashlib.file_digest(stream, 'sha256').digest()).decode()
                if archive.stat().st_size != size or digest != info['narHash']:
                    raise ValueError('exported output NAR differs from registered identity')
                admission.check(size + count*65536 + nx.MARGIN)
                host_command(['nix-store', '--restore', str(destination)], directory, 'restore-'+str(index), admission, input_path=archive)
                actual = host_command(['nix', '--extra-experimental-features', 'nix-command', 'hash', 'path', '--type', 'sha256', '--sri', str(destination)], directory, 'verify-'+str(index), admission).read_text().strip()
                if actual != digest:
                    raise ValueError('restored output NAR identity differs')
                result[output] = {'path': str(destination), 'narHash': digest, 'narSize': size}
            finally:
                archive.unlink()
    return result


def build(workspace, installable, peak, seconds, profile, *, export=True, apply=None, admission=None):
    workspace = workspace.resolve(strict=True)
    if apply is None:
        validate_installable(installable)
    elif installable not in ('.#fpgaSimulation.x86_64-linux', '.#fpgaDevelopment.x86_64-linux'):
        raise ValueError('unsupported parameterized Nix interface')
    if platform.system() != 'Darwin' or platform.machine() != 'x86_64':
        raise ValueError('developer launcher currently supports the designated Intel Mac')
    from build_guard import build_guard
    with (build_guard(workspace) if admission is None else nullcontext()):
        if admission is None:
            admission = nx.active_admission(workspace)
        owner = admission.reservation.owner_sha256
        if admission.initial is None:
            admission.begin()
        else:
            admission.check()
        directory = workspace/'tools/fpgatool/build/nix-developer'/uuid.uuid4().hex
        if directory.resolve() != directory:
            raise ValueError('unsafe developer output directory')
        directory.mkdir(parents=True)
        print(f'Developer logs: {directory}', flush=True)
        with admission.reservation.lock_scratch():
            start_machine(admission, directory)
            nx.verify_machine_connection()
            if nx.podman_json('ps', '--format', 'json'):
                raise ValueError('running containers prevent exclusive developer execution')
            source, drv = evaluate(workspace, installable, directory, admission, **({"apply": apply} if apply else {}))
        identity = {'source': source, 'installable': installable, 'derivation': drv,
                    'qualification': False, 'status': 'running'}
        atomic(directory/'developer.json', identity)
        print(f'Source: {source}\nDerivation: {drv}', flush=True)
        try:
            execution = nx.run_build(workspace, owner, drv, admission.peak, seconds=seconds,
                                     profile=profile, admission=admission,
                                     prepare=prepare_transfer, live_logs=True)
            record = json.loads((execution/'attempt.json').read_text())
            identity.update(status='passed', execution=str(execution), outputs=record['outputs'],
                            cache=record['cache'], transfer=record['transfer'])
            print(f"Execution logs: {execution}\nCache: {record['cache']}")
            for output in record['outputs']:
                print(f'Linux output: {output}\nGuest file path: {record["guest_mount"]}/store/{Path(output).name}')
            if export:
                # Bind the ordinary export marker to its already verified execution
                # before any container can start, including across host process loss.
                atomic(directory/'developer.json', dict(identity, status='running'))
                identity['host_outputs'] = export_outputs(directory, execution, record, admission)
                for item in identity['host_outputs'].values():
                    print(f'Host artifact: {item["path"]}')
            if (execution/'build.log').exists():
                print((execution/'build.log').read_text())
        except BaseException as exc:
            identity.update(status='failed', error=f'{type(exc).__name__}: {exc}')
            raise
        finally:
            try:
                identity['capacity'] = admission.check()
            except BaseException as exc:
                identity.update(status='failed', reconciliation_error=str(exc))
                raise
            finally:
                atomic(directory/'developer.json', identity)
        return directory


def configure_options(parser):
    group = parser.add_argument_group('Linux Nix developer options (local flake installables only)')
    group.add_argument('--seconds', type=int, help='Linux execution deadline (default: 900)')
    group.add_argument('--profile', choices=('default', 'raster', 'simulation'), help='bounded guest execution profile')
    group.add_argument('--no-link', action='store_true', default=None, help='Nix-compatible spelling; never create a store result link')
    group.add_argument('-L', '--print-build-logs', action='store_true', default=None, help='Nix-compatible spelling; build logs are always retained')
    group.add_argument('--no-export', action='store_true', default=None, help='retain only the guest output and host logs')


def run_cli(args, installable):
    def interrupt(signum, frame):
        raise KeyboardInterrupt(f'signal {signum}')
    old = signal.signal(signal.SIGTERM, interrupt)
    try:
        validate_installable(installable)
        profile = args.profile or 'default'
        seconds = args.seconds if args.seconds is not None else 900
        peak = args.peak_bytes
        if peak is not None:
            raise ValueError("--peak-bytes is no longer needed for interactive Nix builds")
        if not 2 <= seconds <= 3600:
            raise ValueError('invalid execution deadline')
        from generate_inputs import prepare_build_inputs
        prepare_build_inputs(ROOT)
        build(ROOT, installable, peak, seconds, profile, export=not args.no_export)
        return 0
    except KeyboardInterrupt as exc:
        print(f'Developer build interrupted: {exc}', file=sys.stderr)
        return 130
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f'Developer build failed: {exc}', file=sys.stderr)
        return 1
    finally:
        signal.signal(signal.SIGTERM, old)
