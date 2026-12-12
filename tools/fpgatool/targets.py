"""Discover, describe and dispatch named FPGA build recipes."""
from pathlib import Path
import json

from build_manifest import (Attempt, ManifestError, digest, file_identity, reserve_attempt,
                            resolved_recipe, source_files, source_identity)
from netlist_compression import capture_reservation, compress_retained_netlists
from recipes import WORKSPACE, RecipeError, discover_recipes, preparation_command


def registry_for(engine):
    if engine not in ('legacy', 'nix'):
        raise RecipeError(f'unknown implementation engine: {engine}')
    return discover_recipes()


def list_targets(project=None, *, engine='legacy', check=False, as_json=False):
    if check or as_json:
        from nix_targets import discover, check_flake_registry
        registry, raw = discover(WORKSPACE)
        if check:
            check_flake_registry(WORKSPACE, raw)
    else:
        registry = registry_for(engine)
    if project is not None and not any(recipe.owner == project for recipe in registry.recipes):
        raise RecipeError(f'unknown target project: {project}')
    selected = [recipe for recipe in registry.recipes if project is None or recipe.owner == project]
    if as_json:
        print(json.dumps({recipe.id: raw[recipe.id] for recipe in selected}, indent=2, sort_keys=True))
    else:
        for recipe in selected:
            aliases = ', '.join(recipe.aliases) or '-'
            print(f'{recipe.id}\t{recipe.kind}\t{recipe.board}\t{recipe.backend}\t{aliases}')
    if check:
        import sys
        print(f'Validated {len(registry.recipes)} targets against the Git-backed Nix flake.', file=sys.stderr)


def effective_options(recipe, tool):
    board = tool.board_config(recipe.board)
    options = {'board': recipe.board, 'device': board['fpga'], 'constraints': board['backend']['constraints'],
               'backend': recipe.backend}
    if recipe.implementation and recipe.implementation.verify:
        options['verification'] = recipe.implementation.verify
    if recipe.backend == 'fpgatool-vivado':
        options.update(profile='vivado-2024.2', bitstream=recipe.implementation.bitstream,
                       synthesis=recipe.implementation.synthesis,
                       constraints='toolchain/vivado/blink.xdc')
        return options
    if recipe.implementation:
        impl = recipe.implementation
        options.update(synthesis=impl.synthesis, comb=impl.synthesis == 'explicit-registers',
                       seed=impl.seed if impl.seed is not None else 1,
                       seed_source='recipe' if impl.seed is not None else 'profile default',
                       transforms=list(impl.transforms), bitstream=impl.bitstream,
                       fixed_elaboration=impl.fixed_elaboration,
                       timing_model=impl.timing_model, clock_free=recipe.acceptance.clock_free,
                       profile='generic-split')
        if impl.transforms:
            options.update(padding_names=list(impl.padding_names), padding_marked_names=list(impl.padding_marked_names),
                           padding_count=impl.padding_count, buffer_parity=impl.buffer_parity)
    if recipe.machine is not None:
        options.update(profile='linked-machine', machine=recipe.machine)
    return options


def describe_target(tool, selected, *, engine='legacy'):
    recipe = registry_for(engine).resolve(selected)
    print(json.dumps({'recipe': resolved_recipe(recipe, WORKSPACE),
                      'options': effective_options(recipe, tool)}, indent=2, sort_keys=True))


def source_scope(recipe):
    root = WORKSPACE / 'tools/fpgatool'
    paths = [*recipe.inputs, recipe.path, root/'boards', root/'toolchain', root/'toolchain.lock.toml',
             root/'scripts', root/'fpgatool.py', root/'targets.py', root/'recipes.py',
             root/'implementation.py', root/'nix_boards.py', root/'build_manifest.py', root/'netlist_compression.py',
             root/'storage_policy.py', root/'build_guard.py', root/'storage-policy.json', root/'examples']
    if recipe.projection_sha256 is not None:
        paths.extend((WORKSPACE/'nix/targets', WORKSPACE/'nix/schemas/target.nix',
                      WORKSPACE/'nix/lib/targets.nix', WORKSPACE/'flake.lock',
                      WORKSPACE/'nix/boards.nix', WORKSPACE/'nix/schemas/board.nix',
                      WORKSPACE/'nix/lib/boards.nix', WORKSPACE/'nix/hardware/basys3/board.nix',
                      root/'nix_targets.py'))
    if recipe.backend == 'fpgatool-vivado' or (recipe.implementation and recipe.implementation.verify):
        paths.append(root/'vivado_backend.py')
    if recipe.implementation and recipe.implementation.verify:
        paths.extend((root/'pypeline_parity.py', root/'bounded_podman.py'))
    if recipe.preparation is not None and recipe.id == 'raster-engine/runtime':
        # The existing preparation stages all top-level Python modules, not just
        # the production import subset. Record that actual input scope.
        paths.extend(sorted((WORKSPACE/'projects/raster-engine').glob('*.py')))
        paths.append(WORKSPACE/'projects/raster-engine/fonts/Anana-Regular-v2.bin')
    # Resolved input coverage does not establish the identity of the lexical
    # entry itself. It may be an alias outside the declared input scopes.
    if recipe.entry is not None:
        paths.append(recipe.entry)
    return [*paths, *recipe.qualification.fixtures]


def build_target(tool, args):
    from source_build import named_recipe
    from nix_targets import build
    from argparse import Namespace
    try:
        recipe = named_recipe(discover_recipes(), args)
        from nix_targets import PARITY_TARGETS
        if not getattr(args, 'backend', None) and recipe.id not in PARITY_TARGETS:
            return build(tool, args)
        return build(tool, Namespace(**{**vars(args), 'target': recipe.id, 'backend': None, 'engine': 'nix'}))
    except ValueError as exc:
        raise tool.FPGAToolError(str(exc)) from exc


def build_legacy_target(tool, args):
    """Retained for T11 caller audit; public named builds use Nix above."""
    try:
        registry = discover_recipes()
        recipe = registry.resolve(args.target)
        from nix_targets import STANDARD_TARGETS, PARITY_TARGETS
        if recipe.id in PARITY_TARGETS:
            from nix_targets import build
            from argparse import Namespace
            backend = getattr(args, 'backend', None)
            selected = recipe.id
            if backend == 'vivado' and not selected.endswith('-vivado'):
                selected += '-vivado'
            if backend == 'openxc7' and selected.endswith('-vivado'):
                raise RecipeError(f'{selected}: no OpenXC7 recipe')
            selected_recipe = registry.resolve(selected)
            if getattr(args, 'comb', False) and selected_recipe.implementation.synthesis != 'explicit-registers':
                raise RecipeError(f'{selected}: timing sweep cannot be overridden with --comb')
            return build(tool, Namespace(**{**vars(args), 'target': selected, 'backend': None, 'engine': 'nix'}))
        if recipe.machine is not None or recipe.id in STANDARD_TARGETS - {'examples/blink'}:
            from nix_targets import build
            return build(tool, args)
        backend = getattr(args, 'backend', None)
        if backend == 'vivado' and recipe.backend == 'fpgatool-openxc7':
            other = next((item for item in registry.recipes if item.id == recipe.id + '-vivado'), None)
            if other and other.backend == 'fpgatool-vivado' and (other.board, other.entry) == (recipe.board, recipe.entry):
                recipe = other
        vivado = recipe.backend == 'fpgatool-vivado'
        if (backend == 'openxc7' and vivado) or (backend == 'vivado' and not vivado):
            raise RecipeError(f'{recipe.id}: no {backend} recipe; see ./fpga targets for supported profiles')
        if recipe.kind != 'board':
            raise RecipeError(f'{recipe.id} is a simulation target, not a board build')
        if args.board != recipe.board:
            raise RecipeError(f'{recipe.id} is qualified for {recipe.board} only')
        prep = recipe.preparation
        if prep is not None:
            # No recipe may grant itself host code execution.
            if recipe.id != 'raster-engine/runtime' or recipe.backend != 'fpgatool-openxc7':
                raise RecipeError(f'{recipe.id}: preparation is not trusted')
            if prep.script != WORKSPACE/'projects/raster-engine/scripts/prepare_raster_engine.py':
                raise RecipeError('raster preparation script is not the reviewed entry point')
            if prep.generated_entry.as_posix() != 'raster-engine-source/raster_rounded.py':
                raise RecipeError('raster preparation output does not match its implementation profile')
            parent = tool.BUILD_ROOT / prep.generated_entry.parent
            if parent.resolve() != parent.absolute():
                raise RecipeError('unsafe or preexisting raster preparation output path')
        elif recipe.backend not in ('fpgatool-openxc7', 'fpgatool-vivado') or recipe.entry is None:
            raise RecipeError(f'{recipe.id}: unsupported direct build profile')
        elif not recipe.entry.resolve().is_relative_to(tool.ROOT.resolve()):
            raise RecipeError(f'{recipe.id}: direct source must be visible to fpgatool container')
        options = effective_options(recipe, tool)
        if vivado:
            from vivado_backend import check_profile
            if recipe.id == 'examples/blink-vivado' and recipe.entry != tool.ROOT/'examples/blink.py':
                raise RecipeError('Vivado Blink requires its reviewed design entry')
            check_profile(recipe, options['device']['part'])
        from storage_reclaim import prepare_admission
        from storage_policy import read_capacity_owner
        owner=getattr(args,'capacity_owner_sha256',None)
        if owner is not None:
            raw,digest=read_capacity_owner(owner)
            args.capacity_owner_sha256=prepare_admission(WORKSPACE,digest,json.loads(raw)['peak_bytes'])
        from build_guard import current_guard
        if current_guard() is not None:
            reservation = current_guard()
        elif vivado or recipe.implementation.verify:
            from storage_policy import build_reservation
            reservation = build_reservation(WORKSPACE, getattr(args, 'capacity_owner_sha256', None))
        else:
            reservation = capture_reservation(WORKSPACE, getattr(args, 'capacity_owner_sha256', None))
        directory = reserve_attempt(tool.BUILD_ROOT, recipe.board, recipe.id)
        attempt = Attempt(directory, WORKSPACE, recipe, args.target, options)
    except (ValueError, OSError) as exc:
        raise tool.FPGAToolError(str(exc)) from exc

    print(f'Building {recipe.id}: {directory}', flush=True)
    from implementation import run_generic_named
    try:
        scope = source_scope(recipe)
        attempt.data['source'] = attempt.stage('source-identity', lambda: source_identity(WORKSPACE, scope))
        attempt.data['toolchain']['pins'] = tool.lock_config()
        attempt.data['qualification']['fixtures'] = source_files(WORKSPACE, recipe.qualification.fixtures)
        attempt.write()
        entry = recipe.entry
        if prep is not None:
            name = directory.name
            entry = tool.BUILD_ROOT / prep.generated_entry.parent / name / prep.generated_entry.name
            expected_entry = entry.absolute()
            if entry.resolve() != expected_entry or entry.parent.exists():
                raise ManifestError('unsafe or preexisting raster preparation output path')
            command = preparation_command(registry, args.target, trusted=True, attempt=name)
            attempt.command(tool, 'prepare', command + ['--reserved-attempt'], log_path=directory/'prepare.log')
            if entry.resolve() != expected_entry or not entry.is_file() or directory.resolve() != directory.absolute():
                raise ManifestError('raster-engine source preparation produced no safe build entry')
            attempt.data['staged_source'] = attempt.stage('staged-source-identity', lambda: staged_identity(entry.parent))
            attempt.write()
        if vivado:
            from vivado_backend import run_vivado
            with reservation.lock_scratch():
                run_vivado(tool, directory, recipe, attempt, reservation)
        elif recipe.implementation.verify:
            with reservation.lock_scratch():
                reservation.check_scratch(directory, 0)
                run_generic_named(tool, directory, recipe, attempt, reservation=reservation)
                reservation.check_scratch(directory, 0)
        else:
            from contextlib import nullcontext
            with reservation.lock_scratch() if reservation is not None else nullcontext():
                run_generic_named(tool, directory, recipe, attempt, **({'entry': entry} if prep else {}))
        result = directory/(recipe.implementation.bitstream+'.bit')
        def verify_result():
            if result.is_symlink() or not result.is_file() or not result.stat().st_size:
                raise ManifestError(f'implementation produced no regular bitstream: {result}')
            if prep is not None and staged_identity(entry.parent) != attempt.data['staged_source']:
                raise ManifestError('staged source identity changed during build')
            if source_identity(WORKSPACE, scope) != attempt.data['source']:
                raise ManifestError('source identity changed during build')
            return file_identity(result, directory)
        attempt.data['bitstream'] = attempt.stage('verify-result', verify_result)
    except BaseException as exc:
        attempt.finish(exc)
        if isinstance(exc, (ValueError, OSError)):
            raise tool.FPGAToolError(f'{exc}; see {attempt.path}') from exc
        raise
    attempt.finish()
    compress_retained_netlists(directory, reservation)
    if reservation is not None and current_guard() is None:
        from storage_reclaim import completion
        completion(WORKSPACE, reservation.owner_sha256, directory)
    print(f'✓ Built {result}', flush=True)
    return result


def staged_identity(root):
    from build_manifest import excluded
    rows = []
    for path in sorted(root.rglob('*')):
        if excluded(path.relative_to(root)):
            continue
        if path.is_symlink():
            raise ManifestError(f'unexpected staged source symlink: {path.name}')
        if path.is_file():
            rows.append(file_identity(path, root))
    return {'path': 'build/' + root.parent.name + '/' + root.name, 'files': rows, 'sha256': digest(rows)}
