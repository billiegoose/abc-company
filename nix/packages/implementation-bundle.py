"""Validate and translate immutable stage bundles to/from the shared native ABI."""
import hashlib
import json
from pathlib import Path
import shutil
import sys


def load(path):
    return json.loads(path.read_text())


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write(path, data):
    path.write_text(json.dumps(data, sort_keys=True, indent=2, allow_nan=False)+'\n')


def inventory(root):
    result = {}
    for p in sorted(root.rglob('*')):
        if p.is_symlink() or not (p.is_dir() or p.is_file()):
            raise ValueError(f'non-regular bundle member: {p}')
        if p.is_file() and p != root/'stage-manifest.json':
            name = p.relative_to(root).as_posix()
            result[name] = dict(path=name, format=p.suffix.lstrip('.'), bytes=p.stat().st_size, sha256=sha(p))
    return result


def verify(root, stage, device):
    manifest = load(root/'stage-manifest.json')
    if (manifest['schema'], manifest['stage'], manifest['backend'], manifest['device'], manifest['status']) != (1, stage, 'openxc7', device, 'succeeded'):
        raise ValueError('unexpected upstream stage identity')
    actual = inventory(root)
    if len(manifest['artifacts']) != len(actual) or {a['path']: a for a in manifest['artifacts']} != actual:
        raise ValueError('upstream artifact inventory or digest mismatch')
    if load(root/'input-receipt.json') != {k: v for k, v in manifest.items() if k not in ('status', 'artifacts')}:
        raise ValueError('upstream receipt differs from manifest')
    return manifest


def copy(src, dest):
    if not src.is_file() or src.is_symlink():
        raise ValueError(f'missing regular artifact: {src}')
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)


def prepare(stage, prior, scratch, device):
    verify(prior, 'elaborate' if stage == 'map' else 'map', device)
    native = scratch/'pipelinec'
    if stage == 'map':
        names = load(prior/'rtl-files.json')
        if not names or len(set(names)) != len(names) or 'rtl/top/top.vhd' not in names:
            raise ValueError('invalid ordered RTL inventory')
        for name in names:
            p = Path(name)
            if p.is_absolute() or '..' in p.parts or p.parts[0] != 'rtl' or p.suffix != '.vhd':
                raise ValueError(f'invalid RTL name: {name}')
            copy(prior/p, native/Path(*p.parts[1:]))
        expected = ['ghdl', '--std=08', '-frelaxed', *('../'+n.removeprefix('rtl/') for n in names), '-e', 'top']
        script = prior/'rtl/top/top_yosys.ys'
        lines = script.read_text().splitlines()
        if (load(prior/'top.json') != {'entity': 'top', 'language': 'vhdl', 'standard': '08', 'source': 'rtl/top/top.vhd'}
                or not lines or lines[0].split() != expected
                or lines[1:] != ['synth_xilinx -flatten -abc9 -arch xc7 -top top', 'write_json top.json']):
            raise ValueError('incorrect final mapping handoff')
        copy(script, native/'top/top_yosys.ys')
        (native/'vhdl_files.txt').write_text('\n'.join(n.removeprefix('rtl/') for n in names)+'\n')
    else:
        copy(prior/'netlist.json', native/'top/top.json')
    copy(prior/'clocks.py', native/'clocks.py')


def publish(stage, prior, native, out, receipt, log):
    manifest = load(receipt)
    device = manifest['device']
    verify(prior, 'elaborate' if stage == 'map' else 'map', device)
    top = native/'pipelinec/top'
    out.mkdir()
    for name in ('pins.xdc', 'clocks.py', 'clocks.json'):
        copy(prior/name, out/name)
    if stage == 'map':
        copy(top/'top.json', out/'netlist.json')
        for item in sorted(top.iterdir()):
            if item.name != 'top.json':
                copy(item, out/'reports/mapping'/item.name)
        copy(log, out/'reports/map.log')
    else:
        for name in ('routed.json', 'top.fasm'):
            copy(top/name, out/name)
        copy(top/'timing.json', out/'reports/timing.json')
        copy(native/'route.log', out/'reports/route.log')
        if manifest['options']['pinAudit']:
            copy(top/'package_pins.csv', out/'reports/package_pins.csv')
    manifest['inputs'] = {'upstream': {'storePath': str(prior), 'manifestSha256': sha(prior/'stage-manifest.json')},
                          'constraints': {'pinsSha256': sha(out/'pins.xdc'), 'clocksSha256': sha(out/'clocks.py')}}
    write(out/'input-receipt.json', manifest)
    manifest['artifacts'] = list(inventory(out).values())
    manifest['status'] = 'succeeded'
    write(out/'stage-manifest.json', manifest)


if __name__ == '__main__':
    action, stage, *args = sys.argv[1:]
    if stage not in ('map', 'route'):
        raise ValueError(stage)
    if action == 'prepare':
        prepare(stage, Path(args[0]), Path(args[1]), args[2])
    elif action == 'publish':
        publish(stage, *map(Path, args))
    else:
        raise ValueError(action)
