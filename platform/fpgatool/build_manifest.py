"""Versioned evidence for a single, exclusively reserved named build attempt."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePath
import platform
import subprocess
import tempfile
from uuid import uuid4

from recipes import PRIVATE_PATH_COMPONENTS, recipe_digest


class ManifestError(ValueError):
    pass


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def file_identity(path, root):
    return {'path': path.relative_to(root).as_posix(), 'bytes': path.stat().st_size,
            'sha256': sha256(path)}


def qualification_metadata(path):
    return path.parts[:2] == ('nix', 'targets') and path.name == 'qualification.yaml'


def excluded(path):
    return (qualification_metadata(path) or any(part in PRIVATE_PATH_COMPONENTS for part in path.parts)
            or path.name == '.DS_Store' or path.suffix in ('.pyc', '.pyo'))


def reject_chained_symlinks(workspace, path):
    """Inspect every component, including components introduced by a link target.

    A single link is supported; resolving a second link is deliberately rejected
    rather than losing its identity in Path.resolve(). This also rejects cycles.
    """
    pending = list(path.relative_to(workspace).parts)
    current = workspace
    first_link = None
    while pending:
        part = pending.pop(0)
        if part == '..':
            current = current.parent
            if not current.is_relative_to(workspace):
                raise ManifestError(f'unsafe source input: {path.relative_to(workspace)}')
            continue
        candidate = current / part
        if not candidate.is_symlink():
            current = candidate
            continue
        if first_link is not None:
            raise ManifestError(f'chained source symlinks are unsupported: '
                                f'{first_link.relative_to(workspace)} -> '
                                f'{candidate.relative_to(workspace)}')
        first_link = candidate
        target = Path(os.readlink(candidate))
        if target.is_absolute():
            if not target.is_relative_to(workspace):
                raise ManifestError(f'unsafe source input: {path.relative_to(workspace)}')
            current = workspace
            target = target.relative_to(workspace)
        pending = list(target.parts) + pending


def source_files(workspace, paths):
    """Hash actual files, including non-generated untracked inputs; never escape.

    Directory inputs are conservative scopes, not an assertion of an import graph.
    Internal file symlinks record both their spelling and actual target identity.
    Directory symlinks are rejected rather than recursively following aliases.
    Chained symlinks are unsupported, including links in ancestor components.
    """
    workspace = workspace.resolve()
    entries = {}

    def visit(path):
        rel = path.relative_to(workspace)
        if excluded(rel):
            return
        reject_chained_symlinks(workspace, path)
        resolved = path.resolve(strict=True)
        if not resolved.is_relative_to(workspace) or excluded(resolved.relative_to(workspace)):
            raise ManifestError(f'unsafe source input: {rel}')
        # Record symlinked ancestors even when the requested leaf is a regular file.
        for parent in reversed(path.parents):
            if parent == workspace or not parent.is_relative_to(workspace) or not parent.is_symlink():
                continue
            link = os.readlink(parent)
            entries[parent.relative_to(workspace).as_posix()] = {
                'path': parent.relative_to(workspace).as_posix(), 'bytes': len(os.fsencode(link)),
                'sha256': hashlib.sha256(os.fsencode(link)).hexdigest(), 'symlink': link}
        if path.is_symlink():
            if not resolved.is_file():
                raise ManifestError(f'unsupported source directory symlink: {rel}')
            row = file_identity(path, workspace)
            row['symlink'] = os.readlink(path)
            row['resolved_path'] = resolved.relative_to(workspace).as_posix()
            entries[row['path']] = row
            visit(resolved)
        elif path.is_dir():
            for child in sorted(path.iterdir()):
                visit(child)
        elif path.is_file():
            row = file_identity(path, workspace)
            if resolved != path:
                row['resolved_path'] = resolved.relative_to(workspace).as_posix()
                visit(resolved)
            entries[row['path']] = row
        else:
            raise ManifestError(f'not a regular source input: {rel}')

    for path in paths:
        visit(path)
    return [entries[name] for name in sorted(entries)]


def git_bytes(workspace, *args):
    return subprocess.check_output(['git', '-C', str(workspace), *args])


def source_identity(workspace, paths):
    revision = git_bytes(workspace, 'rev-parse', 'HEAD').decode().strip()
    status = git_bytes(workspace, 'status', '--porcelain=v1', '-z', '--untracked-files=all', '--', '.', ':(exclude,glob)nix/targets/**/qualification.yaml')
    tracked = set(os.fsdecode(name) for name in git_bytes(workspace, 'ls-files', '-z').split(b'\0') if name)
    files = source_files(workspace, paths)
    # An actual symlink is an input in its own right: its lexical path must
    # be tracked, irrespective of whether its destination is tracked. A regular
    # file reached through a directory symlink is different: Git tracks the
    # destination file, and source_files records the ancestor symlinks separately.
    untracked = [row['path'] for row in files
                 if row['path'] not in tracked
                 and ('symlink' in row or row.get('resolved_path') not in tracked)]
    # Even an ignored file in a declared input scope must not masquerade as a
    # reconstructible clean input. Generated/private state is excluded above.
    return {'commit': revision, 'dirty': bool(status or untracked),
            'git_status': [os.fsdecode(item) for item in status.split(b'\0') if item],
            'untracked_inputs': untracked, 'files': files, 'input_sha256': digest(files)}


def resolved_recipe(recipe, workspace):
    def convert(value):
        if isinstance(value, Path):
            return value.relative_to(workspace).as_posix()
        if isinstance(value, PurePath):
            return value.as_posix()
        if isinstance(value, dict):
            return {key: convert(item) for key, item in value.items()}
        if isinstance(value, (tuple, list)):
            return [convert(item) for item in value]
        return value

    data = asdict(recipe)
    data.pop('projection_sha256', None)  # separately bound by recipe_sha256
    if data.get("machine") is None:
        data.pop("machine", None)
    if data['implementation'] and data['implementation'].get('verify') is None:
        data['implementation'].pop('verify', None)
    return convert(data)


def reserve_attempt(root, board, target):
    """Reserve via mkdir, never adopt an existing output (even after failure)."""
    root = root.absolute()
    parent = root / board
    if root.resolve() != root or parent.resolve() != parent:
        raise ManifestError('unsafe or preexisting build output path')
    parent.mkdir(parents=True, exist_ok=True)
    prefix = target.replace('/', '_').replace('-', '_')
    name = prefix + '_' + datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_') + uuid4().hex
    directory = parent / name
    directory.mkdir(exist_ok=False)
    return directory


class Attempt:
    def __init__(self, directory, workspace, recipe, requested, options):
        self.directory = directory
        self.workspace = workspace
        self.path = directory / 'build-manifest.json'
        if self.path.exists() or self.path.is_symlink():
            raise ManifestError('attempt manifest already exists')
        self.data = {'schema': 1, 'attempt_id': directory.name, 'target': recipe.id,
                     'requested_target': requested, 'status': 'running', 'started_at': timestamp(),
                     'recipe': resolved_recipe(recipe, workspace), 'recipe_sha256': recipe_digest(recipe),
                     'options': options, 'host_platform': platform.platform(),
                     'worktree_id': hashlib.sha256(os.fsencode(workspace.resolve())).hexdigest(),
                     'source': None, 'staged_source': [], 'toolchain': {}, 'stages': [],
                     'artifacts': [], 'qualification': {'software_hdl': 'not-run', 'physical': 'not-run'},
                     'failure': None}
        self._terminal = False
        self.write()

    def write(self):
        if self._terminal:
            raise ManifestError('attempt already finalized')
        # A reader sees either the prior complete record or the next one.
        with tempfile.NamedTemporaryFile(mode='w', dir=self.directory, prefix='.manifest-', delete=False) as stream:
            temporary = Path(stream.name)
            try:
                json.dump(self.data, stream, indent=2, sort_keys=True, ensure_ascii=True)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
                os.replace(temporary, self.path)
            finally:
                temporary.unlink(missing_ok=True)

    def stage(self, name, action, *, argv=None, log=None):
        record = {'name': name, 'status': 'running', 'started_at': timestamp()}
        if argv is not None:
            # Normalize the checkout path; container paths already are stable.
            record['argv'] = [str(arg).replace(str(self.workspace), '${WORKSPACE}') for arg in argv]
        if log is not None:
            record['log'] = log.relative_to(self.directory).as_posix()
        self.data['stages'].append(record)
        self.write()
        try:
            result = action()
        except BaseException as exc:
            record.update(status='failed', error=str(exc).replace(str(self.workspace), '${WORKSPACE}'))
            if isinstance(exc, subprocess.CalledProcessError):
                record['returncode'] = exc.returncode
            raise
        else:
            record['status'] = 'passed'
            if isinstance(result, subprocess.CompletedProcess):
                record['returncode'] = result.returncode
            return result
        finally:
            record['finished_at'] = timestamp()
            self.write()

    def command(self, tool, name, argv, *, log_path=None):
        def execute():
            result = tool.run(argv, log_path=log_path)
            if isinstance(result, subprocess.CompletedProcess):
                result.check_returncode()
            return result
        return self.stage(name, execute, argv=argv, log=log_path)

    def collect_artifacts(self):
        # Retain evidence files, not transient compiler memoization/cache state.
        # Symlinked outputs are never followed or represented as owned files.
        rows = []
        nix_root = self.directory/'nix' if self.data.get('engine') == 'nix' else None
        for root, dirs, files in os.walk(self.directory, followlinks=False):
            root = Path(root)
            # Exported immutable bundles are evidence, not checkout source
            # scopes. A nested build/ directory can be a required stage input.
            complete = nix_root is not None and root.is_relative_to(nix_root)
            if complete and any((root/name).is_symlink() for name in dirs + files):
                raise ManifestError('symlink in exported Nix artifact bundle')
            if nix_root is not None and root == self.directory and nix_root.is_symlink():
                raise ManifestError('symlinked Nix artifact bundle')
            dirs[:] = sorted(name for name in dirs if not (root/name).is_symlink()
                             and (complete or (name != 'cache' and not excluded(Path(name)))))
            for name in sorted(files):
                path = root/name
                if path == self.path or path.is_symlink():
                    continue
                if not complete and (name.startswith('.manifest-') or excluded(Path(name))):
                    continue
                if path.is_file():
                    rows.append(file_identity(path, self.directory))
                elif complete:
                    raise ManifestError('non-regular file in exported Nix artifact bundle')
        self.data['artifacts'] = sorted(rows, key=lambda row: row['path'])

    def finish(self, error=None):
        if self._terminal:
            raise ManifestError('attempt already finalized')
        try:
            self.collect_artifacts()
        except Exception as exc:
            self.data['artifact_inventory_error'] = str(exc)
            if error is None:
                self.data.update(status='failed', failure={'type': type(exc).__name__, 'message': str(exc)},
                                 finished_at=timestamp())
                self.write()
                self._terminal = True
                raise
        self.data['status'] = 'failed' if error is not None else 'succeeded'
        if error is not None:
            self.data['failure'] = {'type': type(error).__name__, 'message': str(error).replace(str(self.workspace), '${WORKSPACE}')}
            if isinstance(error, subprocess.CalledProcessError):
                self.data['failure']['returncode'] = error.returncode
        self.data['finished_at'] = timestamp()
        self.write()
        self._terminal = True
