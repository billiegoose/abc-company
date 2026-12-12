"""Explicit development modules through the existing bounded Nix executor."""
import json
from pathlib import Path
import subprocess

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
