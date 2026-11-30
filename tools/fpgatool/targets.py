"""Maintained build targets; each owns an explicit qualified recipe."""
from datetime import datetime, timezone
import sys
from uuid import uuid4

TARGETS = ('raster-engine', 'raster-engine-runtime-font', 'raster-engine-hot-font')


def build_target(tool, args):
    if args.target not in TARGETS:
        raise tool.FPGAToolError(f'unknown build target: {args.target}')
    if args.board != 'basys3':
        raise tool.FPGAToolError('raster-engine is qualified for basys3 only')
    from implementation import run_raster_openxc7
    name = 'raster_engine_' + datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_') + uuid4().hex[:8]
    project = tool.ROOT.parents[1] / 'projects/raster-engine'
    build = tool.BUILD_ROOT / 'basys3' / name
    entry = tool.BUILD_ROOT / 'raster-engine-source' / name / 'raster_rounded.py'
    print(f'Preparing raster-engine target: {build}', flush=True)
    command = [sys.executable, str(project / 'scripts/prepare_raster_engine.py'), name]
    if args.target == 'raster-engine-runtime-font':
        command.append('--runtime-font')
    elif args.target == 'raster-engine-hot-font':
        command.append('--hot-font')
    tool.run(command)
    if not entry.is_file() or not build.is_dir():
        raise tool.FPGAToolError('raster-engine source preparation produced no build entry')
    bitstream = 'raster-rounded-1080p60-basys3'
    seed = 1 if args.target == 'raster-engine-runtime-font' else 4
    run_raster_openxc7(tool, build, entry, seed, bitstream, buffer_bram_inputs=True)
    result = build / (bitstream + '.bit')
    if not result.is_file():
        raise tool.FPGAToolError(f'qualified implementation produced no bitstream: {result}')
    print(f'✓ Built {result.relative_to(tool.ROOT)}', flush=True)
    return result
