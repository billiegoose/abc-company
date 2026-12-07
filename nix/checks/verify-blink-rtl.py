"""Check the published Blink artifacts against the qualified legacy attempt."""
import hashlib
import json
from pathlib import Path
import sys


def load(path):
    return json.loads(path.read_text())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(root, synthesis, reference):
    manifest = load(root/'stage-manifest.json')
    if (manifest['schema'], manifest['status'], manifest['stage'], manifest['device']) != (1, 'succeeded', 'elaborate', 'xc7a35tcpg236-1'):
        raise ValueError('unexpected stage identity')
    if manifest['options']['synthesis'] != synthesis:
        raise ValueError('incorrect synthesis mode')
    if manifest['tools']['compilerIdentity']['rev'] != reference['compiler_revision']:
        raise ValueError('compiler revision drift')
    inventory = {p.relative_to(root).as_posix(): p for p in root.rglob('*') if p.is_file() and p != root/'stage-manifest.json'}
    artifacts = manifest['artifacts']
    if len(artifacts) != len(inventory) or {a['path'] for a in artifacts} != set(inventory):
        raise ValueError('artifact inventory mismatch')
    for artifact in artifacts:
        p = inventory[artifact['path']]
        if p.is_symlink() or sha(p) != artifact['sha256'] or p.stat().st_size != artifact['bytes']:
            raise ValueError(f'artifact identity mismatch: {p.name}')
    files = load(root/'rtl-files.json')
    if not files or len(set(files)) != len(files) or set(files) != {p for p in inventory if p.startswith('rtl/') and p.endswith('.vhd')}:
        raise ValueError('invalid RTL closure')
    if load(root/'clocks.json') != {'unit': 'MHz', 'clocks': reference['clocks']}:
        raise ValueError('clock mismatch')
    if load(root/'top.json')['entity'] != 'top':
        raise ValueError('top mismatch')
    if synthesis == 'auto-pipelined':
        actual = [{'path': p, 'sha256': sha(root/p)} for p in files]
        if actual != reference['files']:
            raise ValueError('ordered final VHDL differs from qualified legacy reference')
        sweep = load(root/'reports/top/sweep_history.json')
        if not sweep['build_complete'] or not sweep['mains']['blink']['final']['met']:
            raise ValueError('Blink characterization did not meet its goal')
    elif (root/'reports/top/sweep_history.json').exists():
        raise ValueError('fixed-only mode unexpectedly ran a sweep')
    print(f'{synthesis}: {len(files)} RTL files, exact artifact digests and clocks verified')


if __name__ == '__main__':
    auto, fixed, ref = map(Path, sys.argv[1:])
    reference = load(ref)
    verify(auto, 'auto-pipelined', reference)
    verify(fixed, 'explicit-registers', reference)
