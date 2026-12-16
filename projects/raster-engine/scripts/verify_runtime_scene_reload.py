#!/usr/bin/env python3
"""Exact scene replacement regression on the maintained runtime-font firmware.

Requires the normal pinned HDL toolchain and the shared free-space build guard.
No physical hardware is accessed. Only the staged simulation top is modified.
"""
import argparse
from pathlib import Path
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / 'experiments/amber-components'))
from fpga.font_v2 import load_font
from compiler.workspace import resolve_tool_root
from scripts.analyze_x_programs import compile_scene
from scripts.prepare_raster_engine import prepare_target
from simulate_file import simulate_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('attempt', help='Unique Python identifier for staged simulation evidence')
    args = parser.parse_args()
    scene = dict(compile_scene(PROJECT / 'scenes/paint.json'), width=1920, height=1080)
    font = load_font()
    entry = prepare_target(args.attempt)
    build = resolve_tool_root() / 'build/basys3' / args.attempt
    simulate_file(entry.parent, entry, build, scene, font, version=2,
                  reload_cycle=True, distinct_cycle=True, staged_vbi=True,
                  hot_font=True, scene_only=True)


if __name__ == '__main__':
    main()
