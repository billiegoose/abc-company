"""Explicit development inputs through the same pinned Nix simulation stage."""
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


def source_files(source, examples, limit):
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
                if len(files) > 10000 or total > limit:
                    raise ValueError('simulation source exceeds bounded snapshot size')

    for root in (source.parent, examples):
        if root.is_symlink():
            raise ValueError(f'symlink in simulation inputs: {root}')
        if root.is_dir():
            visit(root, root)
    if source not in files:
        raise ValueError(f'design entry is not a simulation source input: {source}')
    return files


def elaborate(source, admission, *, profile='default'):
    import fpgatool as tool
    from nix_developer import build, SOURCE_LIMIT
    source = Path(source).absolute()
    if source.resolve(strict=True) != source:
        raise ValueError(f'symlink in simulation inputs: {source}')
    source.relative_to(tool.ROOT)
    files = source_files(source, tool.ROOT/'examples', SOURCE_LIMIT)
    workspace = tool.ROOT.parent.parent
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
                      900, profile, apply=apply, admission=admission)
    record = json.loads((directory/'developer.json').read_text())
    return Path(next(iter(record['host_outputs'].values()))['path'])
