"""Explicit development modules through the existing bounded Nix executor."""
import json
from pathlib import Path
import subprocess
import tempfile
import hashlib

from recipes import RecipeError
from source_build import RETIRED

STAGES = ('elaborate', 'map', 'route', 'accept', 'pack')


def request(workspace, filename, source, args):
    from nix_boards import evaluate
    module = (Path.cwd() / Path(filename).expanduser()).absolute()
    if module.resolve(strict=True) != module:
        raise RecipeError('development recipe path must not traverse symlinks')
    relative = module.relative_to(workspace).as_posix()
    if module.suffix != '.nix' or module.is_symlink():
        raise RecipeError('development recipe must be a regular repository Nix module')
    # Nix evaluation sees the same tracked modifications as interactive builds.
    tracked = subprocess.check_output(['git', 'ls-files', '-z', '--', relative], cwd=workspace)
    if tracked != relative.encode() + b'\0':
        raise RecipeError('development module must be Git-visible; use git add -N')
    path = json.dumps('/' + relative).replace('${', r'\${')
    raw = evaluate(workspace, '(import (root + "/nix/lib") { inherit lib; }).evalDevelopment [ (root + ' + path + ') ]')
    entry = source.relative_to(workspace).as_posix()
    if raw['design'].get('entry') != entry:
        raise RecipeError('source conflicts with development recipe design.entry')
    if raw['board'] != args.board or raw['backend'] != 'fpgatool-' + (getattr(args, 'backend', None) or 'openxc7'):
        raise RecipeError('board or backend conflicts with development recipe')
    if raw['backend'] != 'fpgatool-openxc7':
        raise RecipeError('development recipes currently support OpenXC7; Vivado needs an explicit registered recipe')
    if getattr(args, 'comb', False) and raw['implementation']['synthesis'] != 'explicit-registers':
        raise RecipeError('--comb conflicts with development synthesis mode')
    if RETIRED in raw['design']['inputs']:
        raise RecipeError('monolithic kitchen-sink source is retired')
    # Keep file names as data, never Nix code. @SOURCE@ is the immutable Git
    # snapshot selected by nix_developer.evaluate, not the mutable host tree.
    stage = getattr(args, 'stage', None) or 'pack'
    if stage not in STAGES:
        raise RecipeError('unsupported development stage')
    expected = json.dumps(json.dumps(raw)).replace('${', r'\${')
    apply = ('f: let g = f { modules = [ (builtins.toPath ("@SOURCE@" + ' + path + ')) ]; }; '
             + 'in assert g.recipe == builtins.fromJSON ' + expected + '; g.' + stage + '.drvPath')
    return raw, apply


def build(tool, args, source):
    from nix_developer import build as realize
    workspace = tool.ROOT.parent.parent
    raw, apply = request(workspace, args.recipe, source, args)
    seconds = getattr(args, 'seconds', None)
    if seconds is None:
        seconds = 900
    if not 2 <= seconds <= 3600:
        raise RecipeError('development deadline must be between 2 and 3600 seconds')
    directory = realize(workspace, '.#fpgaDevelopment.x86_64-linux', None, seconds,
                        getattr(args, 'profile', None) or 'default', apply=apply)
    record = json.loads((directory/'developer.json').read_text())
    output = Path(next(iter(record['host_outputs'].values()))['path'])
    if (getattr(args, 'stage', None) or 'pack') != 'pack':
        return output
    bit = output / (raw['implementation']['bitstream'] + '.bit')
    if not bit.is_file() or bit.is_symlink():
        raise RecipeError(f'Nix development output has no expected bitstream: {bit}')
    return bit


def staged_request(workspace, entry, files, implementation, acceptance, stage='pack'):
    """Build a typed graph over an explicitly enumerated staged design closure.

    Files are relative to the workspace and copied into the store under the
    normal Nix source selector; no generated shell commands are executable.
    """
    from nix_developer import SOURCE_LIMIT
    from recipes import parse_implementation, parse_acceptance
    workspace = Path(workspace).resolve(strict=True)
    entry = Path(entry).absolute()
    files = set(Path(p).absolute() for p in files) | {entry}
    constraints = workspace/'tools/fpgatool/boards/basys3/pins.xdc'
    files.add(constraints)
    if len(files) > 10000 or stage not in STAGES:
        raise RecipeError('invalid staged development request')
    total = 0
    for path in sorted(files):
        if path.resolve(strict=True) != path or not path.is_file() or not path.is_relative_to(workspace):
            raise RecipeError(f'unsafe staged input: {path}')
        total += path.stat().st_size + 4096
    if total > SOURCE_LIMIT:
        raise RecipeError('staged development source exceeds snapshot bound')
    # Store the generated files under a stable logical path, not build/ or
    # the transient attempt name. The source selection remains explicit.
    parent = entry.parent
    examples = workspace / "tools/fpgatool/examples"
    rename = {}
    for path in sorted(files):
        if path == constraints or path.is_relative_to(examples):
            logical = path.relative_to(workspace).as_posix()
        elif path.is_relative_to(parent):
            logical = 'tools/fpgatool/staged/experiments/design/' + path.relative_to(parent).as_posix()
        else:
            raise RecipeError(f"staged input outside declared design and library roots: {path}")
        if path.name in {'capture.json', 'developer.json', 'attempt.json', 'stage-manifest.json', 'input-receipt.json'}:
            raise RecipeError(f'generated receipt is not a design input: {path}')
        if path == workspace/RETIRED or logical in rename or any(part.startswith('.') or part in {'build', 'out', 'cache', '__pycache__', 'node_modules', 'result', 'credentials'} for part in Path(logical).parts):
            raise RecipeError(f'colliding staged input: {logical}')
        rename[logical] = path
    impl = parse_implementation(implementation, 'fpgatool-openxc7')
    acceptance = {'max_hold_violations': 0, 'require_device_id': True, **acceptance}
    parse_acceptance(acceptance, impl)
    raw = dict(board='basys3', backend='fpgatool-openxc7',
               design=dict(entry=next(name for name, path in rename.items() if path == entry),
                           inputs=sorted(rename)), implementation=implementation, acceptance=acceptance)
    return raw, rename


def staged_build(workspace, entry, files, implementation, acceptance, *, stages=('pack',), seconds=3600, profile='raster'):
    """Realize selected stages of one typed development graph under one guard.

    A private frozen source tree supplies Nix's explicit file selector. Each
    realization uses the same graph and immutable source identity; seed changes
    are route inputs only. Returned paths are the executor's verified exports.
    """
    from build_guard import build_guard
    from nix_developer import build as realize, SOURCE_LIMIT
    workspace = Path(workspace).resolve(strict=True)
    if not stages or len(set(stages)) != len(stages) or any(s not in STAGES for s in stages):
        raise RecipeError('invalid staged development stages')
    if not 2 <= seconds <= 3600:
        raise RecipeError('invalid staged development deadline')
    with build_guard(workspace) as guard:
        raw, rename = staged_request(workspace, entry, files, implementation, acceptance)
        guard.check(SOURCE_LIMIT)
        with tempfile.TemporaryDirectory(prefix='fpga-staged-source-') as temp:
            root = Path(temp).resolve()
            guard.check_scratch(root, SOURCE_LIMIT)
            total = 0
            for logical, original in rename.items():
                destination = root/logical
                destination.parent.mkdir(parents=True, exist_ok=True)
                if original.resolve(strict=True) != original or not original.is_file():
                    raise RecipeError(f'unsafe staged input at snapshot: {original}')
                with original.open('rb') as stream:
                    data = stream.read(SOURCE_LIMIT - total + 1)
                total += len(data) + 4096
                if total > SOURCE_LIMIT:
                    raise RecipeError('staged development snapshot exceeded bound')
                destination.write_bytes(data)
                with original.open('rb') as stream:
                    digest = hashlib.file_digest(stream, 'sha256').digest()
                if digest != hashlib.sha256(data).digest():
                    raise RecipeError(f'staged input changed during snapshot: {original}')
            request = json.dumps(json.dumps(dict(root=str(root), recipe=raw))).replace('${', r'\${')
            result = {}
            for stage in stages:
                apply = ('f: let r = builtins.fromJSON ' + request + '; '
                         'g = f { modules = [ r.recipe ]; stagedRoot = builtins.toPath r.root; }; '
                         'in g.' + stage + '.drvPath')
                directory = realize(workspace, '.#fpgaDevelopment.x86_64-linux', None,
                                    seconds, profile, apply=apply)
                record = json.loads((directory/'developer.json').read_text())
                outputs = record['host_outputs']
                if len(outputs) != 1 or record['status'] != 'passed':
                    raise RecipeError('unexpected staged development result')
                result[stage] = Path(next(iter(outputs.values()))['path'])
            return result


def staged_design_files(workspace, entry):
    from simulation.nix import source_files
    from nix_developer import SOURCE_LIMIT
    return source_files(Path(entry), Path(workspace)/'tools/fpgatool/examples', SOURCE_LIMIT)
