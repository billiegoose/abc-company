"""Verified private Vivado input; no vendor files enter the Nix store."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from uuid import uuid4

from build_manifest import digest, file_identity
from nix_execution import verify_machine_connection

ROOT = Path(__file__).resolve().parent
RECEIPT = Path.home()/'.local/share/abc-company/vivado/2024.2/private-input-v1.json'
RELEASE = '2024.2'
BUILD = '5239630'
PART = 'xc7a35tcpg236-1'
DEVICE_TREE = 'Vivado/2024.2/data/parts/xilinx/artix7'
SCRIPTS = ('vivado_identity.py', 'vivado_backend.py', 'vivado_nix.py', 'bounded_podman.py', 'nix_execution.py', 'podman_host.py', 'host_environment.py',
           'toolchain/vivado/Containerfile', 'toolchain/vivado/bin/vivado',
           'toolchain/vivado/implement.tcl', 'toolchain/vivado/bitstream.tcl',
           'toolchain/vivado/blink.xdc', 'toolchain/vivado/identity.tcl')
# Host supervision and receipt publication are provenance, not vendor inputs.
SEMANTIC_SCRIPTS = tuple(name for name in SCRIPTS if name.startswith('toolchain/'))


def semantic_scripts(rows):
    if not isinstance(rows, list) or any(not isinstance(row, dict) or set(row) != {'path', 'bytes', 'sha256'} for row in rows):
        raise ValueError('invalid private Vivado script inventory')
    names = [row['path'] for row in rows]
    if len(names) != len(set(names)) or not set(SEMANTIC_SCRIPTS).issubset(names):
        raise ValueError('incomplete private Vivado script inventory')
    return [row for row in rows if row['path'] in SEMANTIC_SCRIPTS]


def check_scripts(receipt, current):
    enrolled = receipt['identity']['scripts']
    if semantic_scripts(enrolled) != semantic_scripts(current):
        raise ValueError('private Vivado input changed; explicitly review and enroll a new receipt')


HEX = re.compile(r'[0-9a-f]{64}')


def settings(guest):
    return {'boundary': 'offline-rootless-podman-v1', 'system': 'x86_64-linux',
            'batch_seconds': guest.batch_seconds, 'memory_gib': guest.memory_gib,
            'file_size_mib': guest.file_size_mib, 'bounded': guest.bounded,
            'cpus': None, 'threads': 4, 'network': 'none', 'pull': 'never',
            'user': '1000:1000', 'userns': 'keep-id', 'capabilities': 'none',
            'ld_preload': '/usr/lib/x86_64-linux-gnu/libudev.so.1',
            'locale': 'en_US.UTF-8', 'home': '/tmp', 'installation': 'ro',
            'rootfs': 'ro', 'license': 'local-standard-offline',
            'scratch_bytes': None,
            'scratch_inodes': None}


def installation_identity(guest):
    from vivado_backend import INSTALLATION
    # Stream the original image in the guest. No copied or unpacked installation.
    result = guest.machine('bash', '-ec',
        'p=$1; test -f "$p"; test ! -L "$p"; '
        'source=$(findmnt -n -M "$2" -o SOURCE); '
        'test "$(findmnt -n -M "$2" -o FSTYPE)" = squashfs; '
        'test "$(sudo -n losetup -l -n -O BACK-INO "$source" | tr -d " ")" = "$(stat -c %i "$p")"; '
        'test "$(sudo -n losetup -l -n -O BACK-FILE "$source")" = "$(realpath "$p")"; '
        'before=$(stat -c "%d:%i:%s:%y:%z:%a" "$p"); '
        'test "$(stat -c %a "$p")" = 400; '
        'sha256sum -- "$p"; stat -c %s "$p"; '
        'test "$before" = "$(stat -c "%d:%i:%s:%y:%z:%a" "$p")"',
        'hash-installation', INSTALLATION, guest.mount, capture_output=True, text=True, timeout=300)
    lines = result.stdout.splitlines()
    if len(lines) != 2 or not lines[1].isdecimal() or not lines[0].split() or not HEX.fullmatch(lines[0].split()[0]):
        raise ValueError('invalid private Vivado image identity')
    return {'sha256': lines[0].split()[0], 'bytes': int(lines[1])}


def device_identity(guest):
    # GNU tar canonical stream retains file names, types, modes and bytes.
    # The whole SquashFS digest additionally covers common/shared device data.
    result = guest.machine('bash', '-ec',
        'set -o pipefail; cd "$1"; test -d "$2"; '
        'LC_ALL=C tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner '
        '-cf - -- "$2" | sha256sum', 'hash-artix7', guest.mount, DEVICE_TREE,
        capture_output=True, text=True, timeout=120)
    fields = result.stdout.split()
    if len(fields) != 2 or not HEX.fullmatch(fields[0]):
        raise ValueError('invalid Artix-7 device data digest')
    return {'path': DEVICE_TREE, 'algorithm': 'normalized-gnu-tar-sha256', 'sha256': fields[0]}


def runtime_identity(guest):
    raw = subprocess.check_output(['podman', 'image', 'inspect', '--format',
                                   '{{.Id}} {{.Os}} {{.Architecture}}', guest.image],
                                  text=True, timeout=15).split()
    if len(raw) != 3 or not HEX.fullmatch(raw[0].removeprefix('sha256:')) or raw[1:] != ['linux', 'amd64']:
        raise ValueError('invalid Vivado runtime image identity')
    return {'id': raw[0].removeprefix('sha256:'), 'os': raw[1], 'architecture': raw[2]}


def probe(guest):
    # Always use a fresh, bounded guest scratch tree, including for legacy Blink.
    from bounded_podman import BoundedWorkspace
    from vivado_backend import VIVADO
    name = 'abc-vivado-identity-' + uuid4().hex
    with tempfile.TemporaryDirectory(prefix='identity-', dir=guest.build) as directory:
        workspace = Path(directory)
        (workspace/'identity.tcl').write_bytes((ROOT.parent.parent/'toolchains/fpgatool/toolchain/vivado/identity.tcl').read_bytes())
        scratch = BoundedWorkspace(workspace, name)
        log = workspace/'probe.log'
        argv = guest.container_prefix(name, *scratch.mounts('/work'))
        argv += ['env', 'LC_ALL=en_US.UTF-8', 'LD_PRELOAD=/usr/lib/x86_64-linux-gnu/libudev.so.1',
                 VIVADO, '-mode', 'batch', '-source', 'identity.tcl', '-nolog', '-nojournal']
        guest.run_bounded(argv, log, scratch, name).check_returncode()
        report = log.read_text()
        for marker in (f'IDENTITY_RELEASE {RELEASE}', f'IDENTITY_PART {PART}', 'IDENTITY_PASS'):
            if report.splitlines().count(marker) != 1:
                raise ValueError(f'missing or ambiguous Vivado probe marker: {marker}')
        if not re.search(rf'(?m)^SW Build {BUILD}(?:\s|$)', report):
            raise ValueError('unexpected running Vivado software build')
        return {'release': RELEASE, 'software_build': BUILD, 'part': PART, 'probe': 'synthesis-passed'}


def script_identity(name):
    root = ROOT.parent.parent/'toolchains/fpgatool' if name.startswith('toolchain/') else ROOT
    return file_identity(root/name, root)


def observe(guest):
    before = installation_identity(guest)
    result = {'schema': 1, 'installation': before, 'runtime': runtime_identity(guest),
              'device_data': device_identity(guest), 'vivado': probe(guest),
              'scripts': [script_identity(name) for name in SCRIPTS],
              'execution': settings(guest)}
    if installation_identity(guest) != before:
        raise ValueError('Vivado installation changed during verification')
    return {'identity': result, 'sha256': digest(result)}


def build_identity(receipt, guest, scripts):
    # Different per-stage limits and scripts need distinct dependent identities.
    return digest({'private_input': receipt['sha256'], 'execution': settings(guest),
                   'scripts': scripts})


def verify(receipt, observed):
    if not isinstance(receipt, dict) or set(receipt) != {'identity', 'sha256'} or receipt['sha256'] != digest(receipt['identity']):
        raise ValueError('invalid private Vivado receipt digest')
    if observed['sha256'] != digest(observed['identity']):
        raise ValueError('invalid observed private Vivado identity')
    check_scripts(receipt, observed['identity']['scripts'])
    enrolled = {k:v for k,v in receipt['identity'].items() if k != 'scripts'}
    current = {k:v for k,v in observed['identity'].items() if k != 'scripts'}
    if enrolled != current:
        raise ValueError('private Vivado input changed; explicitly review and enroll a new receipt')
    return receipt['sha256']


@contextmanager
def private_session(guest):
    """Bind the API and SSH observations to the same running rootless machine."""
    if not guest.bounded:
        raise ValueError('private Vivado execution requires bounded scratch')
    verify_machine_connection()
    with guest.session():
        yield


@contextmanager
def verified_session(guest, path=RECEIPT):
    """Admit a canonical bounded private execution session, not an ordinary derivation."""
    if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
        raise ValueError('missing or non-private Vivado receipt')
    receipt = json.loads(path.read_text())
    with private_session(guest):
        observed = observe(guest)
        verify(receipt, observed)
        yield receipt
        if installation_identity(guest) != receipt['identity']['installation']:
            raise ValueError('Vivado installation changed during execution')


def private_mkdir(path):
    # pathlib's parents=True does not apply the requested mode to intermediate
    # directories. Every newly created directory must be private.
    if not path.exists():
        private_mkdir(path.parent)
        path.mkdir(mode=0o700, exist_ok=True)
    if not path.is_dir():
        raise ValueError(f'not a private input directory: {path}')


def publish(path, receipt):
    # Explicit enrollment only; never overwrite an existing identity silently.
    private_mkdir(path.parent)
    fd, temporary = tempfile.mkstemp(prefix='.receipt-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(receipt, stream, indent=2, sort_keys=True)
            stream.write('\n')
        os.link(temporary, path)
    finally:
        os.unlink(temporary)


def main():
    from build_guard import build_guard
    from vivado_backend import VivadoContainer, check_storage, podman_storage
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('enroll', 'verify'))
    parser.add_argument('--receipt', type=Path, default=RECEIPT)
    parser.add_argument('--batch-seconds', type=int, help='optional operator-requested deadline')
    args = parser.parse_args()
    scratch_parent = Path.home()/'.local/share/abc-company/vivado/2024.2'
    with build_guard(ROOT.parents[1]) as reservation, reservation.lock_scratch():
        # Guard even the storage inspection; direct verified_session callers
        # independently receive the same check before opening a guest session.
        verify_machine_connection()
        check_storage(reservation, 1024**3, ROOT, scratch_parent)
        if args.action == 'enroll':
            check_storage(reservation, 65536, args.receipt.parent)
        private_mkdir(scratch_parent)
        with tempfile.TemporaryDirectory(prefix='abc-vivado-id-', dir=scratch_parent) as directory:
            guest = VivadoContainer(reservation, Path(directory), podman_storage(), bounded=True, batch_seconds=args.batch_seconds)
            if args.action == 'enroll':
                with private_session(guest):
                    observed = observe(guest)
                check_storage(reservation, 65536, args.receipt.parent)
                publish(args.receipt, observed)
            else:
                with verified_session(guest, args.receipt) as observed:
                    pass
            print(observed['sha256'])


if __name__ == '__main__':
    main()
