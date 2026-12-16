"""Discover, describe and dispatch named FPGA build recipes."""
from pathlib import Path
import json

from build_manifest import resolved_recipe
from recipes import WORKSPACE, RecipeError


def list_targets(project=None, *, check=False, as_json=False):
    from nix_targets import discover, check_flake_registry
    registry, raw = discover(WORKSPACE)
    if check:
        check_flake_registry(WORKSPACE, raw)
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


def describe_target(tool, selected):
    from nix_targets import discover
    recipe = discover(WORKSPACE)[0].resolve(selected)
    print(json.dumps({'recipe': resolved_recipe(recipe, WORKSPACE),
                      'options': effective_options(recipe, tool)}, indent=2, sort_keys=True))


def source_scope(recipe):
    root = WORKSPACE / 'platform/fpgatool'
    paths = [*recipe.inputs, recipe.path, WORKSPACE/'hardware/boards', WORKSPACE/'hardware/python', (WORKSPACE/'toolchains/fpgatool')/'toolchain', (WORKSPACE/'toolchains/fpgatool')/'toolchain.lock.toml',
             root/'scripts', WORKSPACE/'toolchains/fpgatool/scripts', root/'host_environment.py', root/'podman_host.py', root/'programming/commands.py', root/'fpgatool.py', root/'targets.py', root/'recipes.py',
             root/'implementation.py', root/'nix_boards.py', root/'build_manifest.py', root/'netlist_compression.py',
             root/'storage_policy.py', root/'build_guard.py', root/'storage-policy.json', root/'examples']
    paths.append(WORKSPACE/'platform/fpga_contracts')
    paths.extend((WORKSPACE/'nix/targets', WORKSPACE/'nix/schemas/target.nix',
                  WORKSPACE/'nix/lib/targets.nix', WORKSPACE/'flake.lock',
                  WORKSPACE/'nix/boards.nix', WORKSPACE/'nix/schemas/board.nix',
                  WORKSPACE/'nix/lib/boards.nix', WORKSPACE/'hardware/boards/basys3/board.nix',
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
    from nix_targets import build
    try:
        return build(tool, args)
    except ValueError as exc:
        raise tool.FPGAToolError(str(exc)) from exc
