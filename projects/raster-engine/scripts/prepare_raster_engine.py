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
from fpga.staging import overlay_firmware, prepare_immutable
from compiler.tool import stage


def prepare_firmware(name, build, font, *, rdc2, legacy=False, reserved=False):
    _, directory = stage(name)
    return overlay_firmware(directory, build, font, rdc2=rdc2, legacy=legacy, reserved=reserved)


def prepare_target(name, *, reserved=False):
    if not name.isidentifier():
        raise ValueError('Build name must be a Python identifier')
    from compiler.workspace import resolve_tool_root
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
