#!/usr/bin/env python3
"""Prepare the maintained scene-independent raster-engine firmware.

No scene fixture is needed. Preserve the qualified elaboration module names
and overlay order until a separately qualified source-layout migration.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys

PROJECT = Path(__file__).resolve().parents[1]
HARDWARE = PROJECT / 'firmware'
sys.path.insert(0, str(PROJECT))
from fpga.tool import stage


def prepare_firmware(name, build, font, *, rdc2, legacy=False, reserved=False):
    _, directory = stage(name)
    for path in sorted((HARDWARE/'fpga').glob('*.py')):
        shutil.copy2(path, directory/'fpga'/path.name)
    source = directory/'fpga/rounded_top.py'
    if legacy:
        shutil.copy2(PROJECT/'experiments/amber-components/legacy_rounded_top.py', source)
        if font is not None:
            (directory/'fpga/font.bin').write_bytes(font.binary)
        text = source.read_text()
        assert text.count('ROUNDED_VERSION = 1') == 1
        if rdc2:
            text = text.replace('ROUNDED_VERSION = 1', 'ROUNDED_VERSION = 2')
        compile(text, str(source), 'exec')
        source.write_text(text)
    elif font is not None or not rdc2:
        raise ValueError('Canonical firmware requires runtime assets and RDC2')
    if not reserved:
        build.mkdir(parents=True, exist_ok=False)
    (build/'live-rounded.json').write_text(json.dumps(dict(version=2 if rdc2 else 1))+'\n')
    entry = directory/'raster_rounded.py'
    entry.write_text('import sys\nfrom pathlib import Path\n'
                     'sys.path.insert(0, str(Path(__file__).resolve().parents[3]/"examples"))\n'
                     'from fpga.rounded_top import *\n')
    return directory, entry


def prepare_target(name, *, reserved=False):
    if not name.isidentifier():
        raise ValueError('Build name must be a Python identifier')
    from fpga.workspace import resolve_tool_root
    tool = resolve_tool_root()
    build = tool / 'build/basys3' / name
    staged = tool / 'build/raster-engine-source' / name
    if staged.exists() or staged.is_symlink() or (build.exists() and not reserved):
        raise FileExistsError(f'Build attempt already exists: {name}')
    if reserved:
        manifest = json.loads((build/'build-manifest.json').read_text())
        if (build.resolve() != build.absolute() or manifest.get('attempt_id') != name
                or manifest.get('target') != 'raster-engine/runtime' or manifest.get('status') != 'running'
                or {p.name for p in build.iterdir()} - {'build-manifest.json', 'prepare.log'}):
            raise ValueError('Not a fresh reserved raster attempt')
    directory, entry = prepare_firmware(name, build, None, rdc2=True, reserved=reserved)
    (build / 'staged-vbi.json').write_text('{}\n')
    (build / 'runtime-font.json').write_text('{"mode":"hot"}\n')
    return entry


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('name')
    parser.add_argument('--reserved-attempt', action='store_true')
    args = parser.parse_args()
    print(prepare_target(args.name, reserved=args.reserved_attempt))
