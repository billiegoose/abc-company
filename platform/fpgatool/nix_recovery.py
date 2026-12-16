"""Recover only identifiable, terminated ordinary Nix container attempts.

Called under the stable host scratch lock. Neither a missing container nor a
stale host PID alone proves that a remote create request has finished.
"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess

import nix_execution as nx
from storage_reclaim import atomic

UUID = re.compile(r'[0-9a-f]{32}')
CID = re.compile(r'[0-9a-f]{64}')
PHASES = {'missing', 'import', 'verify-inputs', 'outputs', 'cache', 'build', 'closure'}
BUILD = Path('platform/fpgatool/build')
LEGACY_BUILD = Path('tools/fpgatool/build')


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate record field: '+key)
        result[key] = value
    return result


@dataclass(frozen=True)
class Snapshot:
    path: Path
    identity: tuple
    content: bytes

    @classmethod
    def read(cls, path, limit):
        if path.resolve(strict=True) != path:
            raise ValueError(f'noncanonical recovery record: {path}')
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
            s = os.fstat(stream.fileno())
            if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or not 0 < s.st_size <= limit:
                raise ValueError(f'unsafe recovery record: {path}')
            content = stream.read(limit+1)
            identity = cls.file_identity(s)
            if len(content) != s.st_size or cls.file_identity(os.fstat(stream.fileno())) != identity:
                raise ValueError(f'recovery record changed: {path}')
        if cls.file_identity(path.lstat()) != identity:
            raise ValueError(f'recovery record changed: {path}')
        return cls(path, identity, content)

    @staticmethod
    def file_identity(s):
        return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_mode, s.st_nlink

    def data(self):
        result = json.loads(self.content, object_pairs_hook=unique_object)
        if not isinstance(result, dict):
            raise ValueError('expected a recovery record object')
        return result

    def unchanged(self):
        if self != self.read(self.path, max(len(self.content), 1)):
            raise ValueError(f'recovery record changed: {self.path}')

    def replace(self, value):
        self.unchanged()
        atomic(self.path, value)
        return self.read(self.path, 8*1024**2)

    def clear(self):
        self.unchanged()
        self.path.unlink()
        fd = os.open(self.path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def ordinary_record(workspace, data):
    name, phase, raw = (data.get(k) for k in ('container', 'phase', 'attempt'))
    if not all(isinstance(v, str) for v in (name, phase, raw)):
        raise ValueError('invalid marker identity')
    attempt = Path(raw)
    if not attempt.is_absolute() or attempt.resolve(strict=True) != attempt or not UUID.fullmatch(attempt.name):
        raise ValueError('not a canonical ordinary Nix attempt directory')
    if attempt.parent.name not in ('nix-attempts', 'nix-developer'):
        raise ValueError('not an ordinary Nix container attempt')
    previous = attempt.parents[4]
    build = attempt.parent.parent
    if build not in (previous/BUILD, previous/LEGACY_BUILD):
        raise ValueError('attempt is outside the ordinary build tree')
    listing = subprocess.check_output(['git', '-C', str(workspace), 'worktree', 'list', '--porcelain', '-z'], timeout=15)
    registered = {Path(os.fsdecode(row[9:])) for row in listing.split(b'\0') if row.startswith(b'worktree ')}
    if previous not in registered:
        raise ValueError('attempt worktree is no longer registered')
    if attempt.parent.name == 'nix-attempts':
        snapshot = Snapshot.read(attempt/'attempt.json', 8*1024**2)
        record = execution = snapshot.data()
        prefix = 'abc-nix-'+attempt.name
        if phase not in PHASES or name != prefix+'-'+phase or execution.get('phase') != phase:
            raise ValueError('marker phase or name differs from execution attempt')
        if record.get('status') not in ('running', 'failed', 'interrupted'):
            raise ValueError('attempt is not interrupted or in progress')
    else:
        snapshot = Snapshot.read(attempt/'developer.json', 8*1024**2)
        record = snapshot.data()
        match = re.fullmatch(r'abc-nix-([0-9a-f]{32})-export-([0-9]+)', name)
        if not match or phase != 'output-'+match[2] or record.get('qualification') is not False:
            raise ValueError('marker differs from ordinary developer export')
        directory = build/'nix-attempts'/match[1]
        if record.get('execution') != str(directory) or record.get('status') not in ('running', 'failed', 'interrupted'):
            raise ValueError('developer export has no matching execution identity')
        execution = Snapshot.read(directory/'attempt.json', 8*1024**2).data()
        if execution.get('status') != 'passed' or execution.get('derivation') != record.get('derivation'):
            raise ValueError('developer export execution is not verified')
        outputs = execution.get('outputs')
        if not isinstance(outputs, list) or int(match[2]) >= len(outputs):
            raise ValueError('developer export index is not registered')
        prefix = 'abc-nix-'+directory.name
    if (execution.get('schema') != 1 or execution.get('retention') != 'ordinary'
            or execution.get('workspace') != str(previous) or execution.get('peak_bytes', False) is not None
            or execution.get('protected_root', False) is not None
            or execution.get('attempt_id') != prefix.removeprefix('abc-nix-')
            or execution.get('container_prefix') != prefix or execution.get('volume') != nx.VOLUME
            or not isinstance(execution.get('lease_sha256'), str) or not CID.fullmatch(execution['lease_sha256'])
            or not isinstance(execution.get('image'), str) or not isinstance(execution.get('guest_mount'), str)):
        raise ValueError('attempt is not an ordinary automatic-guard Nix execution')
    return snapshot, record, execution


def machine_identity():
    info = nx.verify_machine_connection()
    config, backing = nx.podman_storage()
    if not all(isinstance(info.get(k), str) and info[k] for k in ('Name', 'Created')):
        raise ValueError('cannot identify the local Podman machine')
    s = backing.stat()
    return {'name': info['Name'], 'created': info['Created'], 'backing': str(backing),
            'device': s.st_dev, 'inode': s.st_ino, 'size': s.st_size}


def exists(name):
    result = subprocess.run(['podman', 'container', 'exists', name], timeout=15)
    if result.returncode not in (0, 1):
        raise ValueError(f'Podman cannot establish existence of {name}')
    return result.returncode == 0


def stopped_container(name, execution):
    rows = nx.podman_json('container', 'inspect', name)
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        raise ValueError('ambiguous container inspection')
    row = rows[0]
    state, host = row['State'], row['HostConfig']
    if (row.get('Name') != name or not isinstance(row.get('Id'), str) or not CID.fullmatch(row['Id'])
            or row.get('ImageName') != execution['image']
            or host.get('RestartPolicy', {}).get('Name') != 'no' or host.get('AutoRemove') is not False
            or host.get('NetworkMode') != 'none' or host.get('ReadonlyRootfs') is not True
            or row.get('RestartCount') != 0):
        raise ValueError('container identity or execution policy differs from ordinary Nix attempt')
    mounts = row.get('Mounts')
    if (not isinstance(mounts, list) or len(mounts) != 1 or mounts[0].get('Type') != 'volume'
            or mounts[0].get('Name') != nx.VOLUME or mounts[0].get('Destination') != '/nix'
            or mounts[0].get('Source') != execution['guest_mount']):
        raise ValueError('container does not bind the recorded shared Nix store')
    if (state.get('Status') not in ('exited', 'stopped') or type(state.get('Pid')) is not int or state['Pid'] != 0
            or any(state.get(k) is not False for k in ('Running', 'Paused', 'Restarting', 'Dead'))
            or any(not isinstance(state.get(k), str) or not re.match(r'20\d\d-\d\d-\d\dT', state[k]) for k in ('StartedAt', 'FinishedAt'))):
        raise ValueError(f'container {name} is not definitively terminated (state {state.get("Status")}); wait for execution to finish')
    return row['Id']


def recover(workspace, guard, marker_path, lease):
    """No force removal, no new receipt, no store GC, and no lease mutation."""
    if not marker_path.exists() and not marker_path.is_symlink():
        return
    try:
        marker = Snapshot.read(marker_path, 16384)
        data = marker.data()
        if set(data) not in ({'container', 'attempt', 'phase'},
                             {'container', 'attempt', 'phase', 'machine', 'container_id'}):
            raise ValueError('unknown or malformed execution marker')
        snapshot, record, execution = ordinary_record(workspace, data)
        name = data['container']
        guard.paths.add(snapshot.path.parent)
        config, backing = nx.podman_storage()
        guard.paths.update((config, backing))
        guard.check()
        machine = machine_identity()
        if 'machine' in data and data['machine'] != machine:
            raise ValueError('recorded Podman machine or backing identity changed')
        acknowledged = data.get('container_id')
        if acknowledged is not None and (not isinstance(acknowledged, str) or not CID.fullmatch(acknowledged)):
            raise ValueError('malformed acknowledged container identity')
        image, mount = nx.provisioned_store()
        if (image, mount) != (execution['image'], execution['guest_mount']):
            raise ValueError('recorded Nix store or image differs')
        marker_digest = hashlib.sha256(marker.content).hexdigest()
        proof = record.get('interruption_recovery')
        if proof is not None and (not isinstance(proof, dict) or set(proof) != {'marker_sha256', 'container_id', 'machine'}
                or proof['marker_sha256'] != marker_digest or proof['machine'] != machine
                or not isinstance(proof['container_id'], str) or not CID.fullmatch(proof['container_id'])
                or (acknowledged is not None and proof['container_id'] != acknowledged)):
            raise ValueError('existing recovery proof differs from marker or machine')

        def exclusive():
            marker.unchanged()
            snapshot.unchanged()
            if lease.exists() or lease.is_symlink():
                raise ValueError('an explicit storage maintenance lease appeared')
            if nx.podman_json('ps', '--format', 'json') != []:
                raise ValueError('another active Podman container prevents exclusive recovery')
            if machine_identity() != machine:
                raise ValueError('Podman machine changed during recovery')
            guard.check()
            marker.unchanged()
            snapshot.unchanged()

        present = exists(name)
        if present:
            cid = stopped_container(name, execution)
            if (acknowledged is not None and cid != acknowledged) or (proof is not None and cid != proof['container_id']):
                raise ValueError('container ID changed during recovery')
        else:
            # An acknowledged create cannot subsequently create a second
            # container; a prior durable stopped-state observation also suffices.
            cid = proof['container_id'] if proof is not None else acknowledged
            if cid is None:
                raise ValueError('container absent but remote creation/termination is ambiguous; inspect the original Podman request')
            nx.verify_absent(cid)
        exclusive()
        # Persist the stopped observation before removing the object that
        # proves it. A crash before/after rm can replay this same proof.
        proof = {'marker_sha256': marker_digest, 'container_id': cid, 'machine': machine}
        record.update(status='interrupted', cleanup='unresolved', interruption_recovery=proof,
                      error=f'Interrupted Nix execution recovered at phase {data["phase"]}')
        snapshot = snapshot.replace(record)
        if present:
            exclusive()
            if stopped_container(name, execution) != cid:
                raise ValueError('container identity changed before removal')
            marker.unchanged()
            snapshot.unchanged()
            subprocess.run(['podman', 'rm', cid], check=True, timeout=20)
        nx.verify_absent(name)
        nx.verify_absent(cid)
        nx.machine('sync', timeout=30)
        exclusive()
        nx.verify_absent(name)
        nx.verify_absent(cid)
        record['cleanup'] = 'verified-absent'
        snapshot = snapshot.replace(record)
        exclusive()
        marker.clear()
        print(f'Recovered interrupted Nix execution {name}; diagnostic: {snapshot.path}', flush=True)
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as exc:
        raise ValueError(f'unresolved Nix execution at {marker_path}: {exc}; no new build admitted') from exc
