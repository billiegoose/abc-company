"""Explicit development inputs through the same pinned Nix simulation stage."""
import ast
import json
import os
from pathlib import Path

from build_manifest import excluded


# These are reserved generated names within a design's source scope. The
# common manifest policy supplies the repository-wide private/output names.

GENERATED_DIRECTORIES = frozenset({'cache', 'venv', 'env', '.pytest_cache',
                                   '.mypy_cache', '.ruff_cache', '.tox', '.nox'})
GENERATED_FILES = frozenset({'capture.json', 'developer.json'})
SOURCE_SUFFIXES = frozenset({'.py', '.bin', '.txt', '.json'})


def source_files(source, examples, limit=None, *, shared_roots=()):
    """Select local design sources and shared examples, not producer outputs.

    Exclusions are relative to each selected root: an explicitly staged design
    may itself live under build/, but nested build/cache trees are never inputs.
    Keep untracked staged assets and dynamic Python imports without requiring a
    static import closure or treating Git ignore rules as an asset declaration.
    """
    files = set()
    total = 0

    def visit(directory, root):
        nonlocal total
        for path in sorted(directory.iterdir()):
            relative = path.relative_to(root)
            if (excluded(relative) or path.name in GENERATED_DIRECTORIES
                    or path.name in GENERATED_FILES):
                continue
            if path.is_symlink():
                if path.is_dir() or path.suffix in SOURCE_SUFFIXES:
                    raise ValueError(f'symlink in simulation inputs: {path}')
                continue  # unrelated file type, never admitted
            if path.is_dir():
                # Also recognize virtual environments with custom names.
                if not (path / 'pyvenv.cfg').is_file():
                    visit(path, root)
            elif path.suffix in SOURCE_SUFFIXES and path.is_file() and path not in files:
                files.add(path)
                total += path.stat().st_size + 4096
                if limit is not None and total > limit:
                    raise ValueError('simulation source exceeds bounded snapshot size')

    tool_root = examples.parent
    if source.parent == tool_root:
        # A root-level entry does not implicitly import every host module,
        # test, CLI extension or policy file beside it. Admit its local
        # Python import closure and explicit same-stem asset directory.
        pending = [source]
        while pending:
            path = pending.pop()
            if path in files:
                continue
            if path.is_symlink() or path.resolve() != path or not path.is_file():
                raise ValueError(f'unsafe simulation input: {path}')
            files.add(path)
            total += path.stat().st_size + 4096
            if limit is not None and total > limit:
                raise ValueError('simulation source exceeds bounded snapshot size')
            for node in ast.walk(ast.parse(path.read_bytes(), filename=str(path))):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module else []
                for name in names:
                    parts = name.split('.')
                    for i in range(1, len(parts)+1):
                        module = tool_root.joinpath(*parts[:i])
                        for candidate in (module.with_suffix('.py'), module/'__init__.py'):
                            if candidate.is_file() or candidate.is_symlink():
                                pending.append(candidate)
        assets = tool_root/source.stem
        if assets.is_symlink():
            raise ValueError(f'symlink in simulation inputs: {assets}')
        if assets.is_dir():
            visit(assets, tool_root)
        # Standalone binary assets next to a root-level entry remain supported.
        for path in tool_root.glob("*.bin"):
            if path.is_file() and not path.is_symlink() and path not in files:
                files.add(path)
                total += path.stat().st_size + 4096
                if limit is not None and total > limit:
                    raise ValueError("simulation source exceeds bounded snapshot size")
        # Preserve rejection of unsafe links in the root-level scope.
        for path in tool_root.iterdir():
            if not excluded(Path(path.name)) and path.name not in GENERATED_DIRECTORIES and path.is_symlink() and (path.is_dir() or path.suffix in SOURCE_SUFFIXES):
                raise ValueError(f'symlink in simulation inputs: {path}')
        roots = (examples,)
    else:
        roots = (source.parent, examples)
    for root in (*roots, *shared_roots):
        if root.is_symlink():
            raise ValueError(f'symlink in simulation inputs: {root}')
        if root.is_dir():
            visit(root, root)
    if source not in files:
        raise ValueError(f'design entry is not a simulation source input: {source}')
    return files


def elaborate(source, admission, *, profile='default'):
    import host_environment as tool
    from nix_developer import build
    source = Path(source).absolute()
    if source.resolve(strict=True) != source:
        raise ValueError(f'symlink in simulation inputs: {source}')
    workspace = tool.ROOT.parent.parent
    source.relative_to(workspace)
    files = source_files(source, tool.ROOT/'examples',
                         shared_roots=(workspace/'hardware/python', workspace/'hardware/boards/basys3/python', workspace/'projects/anana-i/anana_i'))
    paths = set(files)
    for path in files:
        paths.update(p for p in path.parents if p.is_relative_to(workspace))
    request = dict(root=str(workspace), paths=sorted(map(str, paths)),
                   entry=source.relative_to(workspace).as_posix(),
                   environment={'FPGATOOL_FONT_RELOAD_CAPTURE': os.environ.get('FPGATOOL_FONT_RELOAD_CAPTURE', '0')})
    # JSON is data inside one escaped Nix string, never interpolated Nix code.
    encoded = json.dumps(json.dumps(request)).replace('${', r'\${')
    apply = '''f: let r = builtins.fromJSON %s; in (f {
      source = builtins.path { name = "simulation-development-source";
        path = builtins.toPath r.root;
        filter = path: type: builtins.elem (toString path) r.paths; };
      inherit (r) entry environment;
    }).elaboration.drvPath''' % encoded
    directory = build(workspace, '.#fpgaSimulation.x86_64-linux', admission.peak,
                      None, profile, apply=apply, admission=admission)
    record = json.loads((directory/'developer.json').read_text())
    return Path(next(iter(record['host_outputs'].values()))['path'])
