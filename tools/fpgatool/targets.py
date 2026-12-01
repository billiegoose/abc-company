"""Legacy named-build entry point backed by discoverable target recipes.

General named dispatch and immutable attempt manifests are a separate task.
Until then only the existing qualified raster implementation is executable.
"""
from datetime import datetime, timezone
from uuid import uuid4

from recipes import WORKSPACE, RecipeError, discover_recipes, preparation_command


def build_target(tool, args):
    try:
        registry = discover_recipes()
        recipe = registry.resolve(args.target)
        if recipe.kind != 'board':
            raise RecipeError(f'{recipe.id} is a simulation target, not a board build')
        if args.board != recipe.board:
            raise RecipeError(f'{recipe.id} is qualified for {recipe.board} only')
        # Preserve the existing, explicitly reviewed preparation trust boundary.
        # No new recipe can opt itself in, including by selecting this backend.
        if recipe.id != 'raster-engine/runtime' or recipe.backend != 'raster-openxc7':
            raise RecipeError(f'{recipe.id}: named dispatch is not implemented for this target yet')
        prep = recipe.preparation
        workspace = WORKSPACE
        if prep.script != workspace / 'projects/raster-engine/scripts/prepare_raster_engine.py':
            raise RecipeError('raster preparation script is not the reviewed entry point')
        if prep.generated_entry.as_posix() != 'raster-engine-source/raster_rounded.py':
            raise RecipeError('raster preparation output does not match its implementation profile')
        name = 'raster_engine_' + datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_') + uuid4().hex[:8]
        command = preparation_command(registry, args.target, trusted=True, attempt=name)
    except RecipeError as exc:
        raise tool.FPGAToolError(str(exc)) from exc
    from implementation import run_raster_openxc7
    build = tool.BUILD_ROOT / recipe.board / name
    entry = tool.BUILD_ROOT / prep.generated_entry.parent / name / prep.generated_entry.name
    root = tool.BUILD_ROOT.resolve()
    expected_entry = root / prep.generated_entry.parent / name / prep.generated_entry.name
    expected_build = root / recipe.board / name

    def safe_paths():
        return entry.resolve() == expected_entry and build.resolve() == expected_build

    if not safe_paths() or entry.parent.exists() or build.exists():
        raise tool.FPGAToolError('unsafe or preexisting raster preparation output path')
    print(f'Preparing {recipe.id} target: {build}', flush=True)
    tool.run(command)
    if not safe_paths() or not entry.is_file() or not build.is_dir():
        raise tool.FPGAToolError('raster-engine source preparation produced no safe build entry')
    options = recipe.implementation
    run_raster_openxc7(tool, build, entry, options.seed, options.bitstream,
                       buffer_bram_inputs='buffer-bram-inputs' in options.transforms,
                       required_clocks=dict(recipe.acceptance.clocks))
    result = build / (options.bitstream + '.bit')
    if not result.is_file():
        raise tool.FPGAToolError(f'qualified implementation produced no bitstream: {result}')
    print(f'✓ Built {result.relative_to(tool.ROOT)}', flush=True)
    return result
