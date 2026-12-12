"""Explicit development inputs through the same pinned Nix simulation stage."""
import json
import os
from pathlib import Path


def elaborate(source, admission, *, profile='default'):
    import fpgatool as tool
    from nix_developer import build, SOURCE_LIMIT
    source = Path(source).resolve(strict=True)
    source.relative_to(tool.ROOT)
    files = set()
    for root in (source.parent, tool.ROOT/'examples'):
        for path in root.rglob('*'):
            if '__pycache__' in path.parts or path.suffix not in ('.py', '.bin', '.txt', '.json'):
                continue
            if path.is_symlink():
                raise ValueError(f'symlink in simulation inputs: {path}')
            if path.is_file():
                files.add(path)
    if len(files) > 10000 or sum(p.stat().st_size + 4096 for p in files) > SOURCE_LIMIT:
        raise ValueError('simulation source exceeds bounded snapshot size')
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
