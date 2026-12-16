"""Resolve compatibility command selections before entering the Nix graph."""
from argparse import Namespace

from recipes import RecipeError

RETIRED = 'platform/fpgatool/examples/kitchen_sink_demo.py'


def compatible(recipe, args):
    if recipe.kind != 'board':
        raise RecipeError(f'{recipe.id}: simulation target cannot produce a bitstream')
    if recipe.board != args.board:
        raise RecipeError(f'{recipe.id}: board conflict; recipe requires {recipe.board}')
    if getattr(args, 'comb', False) and recipe.implementation.synthesis != 'explicit-registers':
        raise RecipeError(f'{recipe.id}: --comb conflicts with auto-pipelined synthesis')
    return recipe


def named_recipe(registry, args):
    recipe = registry.resolve(args.target)
    backend = getattr(args, 'backend', None)
    if backend and recipe.backend != 'fpgatool-' + backend:
        # Historical Blink/parity spelling selects its one explicit counterpart.
        other = next((r for r in registry.recipes if r.id == recipe.id + '-vivado'
                      and r.backend == 'fpgatool-' + backend
                      and (r.board, r.entry) == (recipe.board, recipe.entry)), None)
        if other is None:
            raise RecipeError(f'{recipe.id}: unsupported backend {backend}; see ./fpga targets')
        recipe = other
    return compatible(recipe, args)


def resolve_source(registry, source, args):
    candidates = [r for r in registry.recipes
                  if r.entry is not None and r.entry.resolve() == source.resolve()]
    if not candidates:
        return None
    backend = getattr(args, 'backend', None) or 'openxc7'
    selected = [r for r in candidates if r.board == args.board and r.backend == 'fpgatool-' + backend]
    if len(selected) != 1:
        raise RecipeError(f'{source}: no unique registered recipe for board {args.board}, backend {backend}; select --target')
    return compatible(selected[0], args)


def build_source(tool, args):
    from nix_targets import discover
    from generate_inputs import prepare_build_inputs
    from targets import build_target
    source = tool.normalize_source(args.source, workspace=True)
    if source.suffix.lower() == '.bit':
        raise tool.FPGAToolError('build expects a design source; use load or program for an existing .bit file')
    workspace = tool.ROOT.parent.parent
    if source == (workspace / RETIRED).resolve():
        raise RecipeError('monolithic kitchen-sink source is retired; use --target kitchen-sink')
    prepare_build_inputs(workspace, check=getattr(args, 'command', None) == 'build-prod')
    projection = discover(workspace)
    recipe = resolve_source(projection[0], source, args)
    if recipe:
        if getattr(args, 'recipe', None):
            raise RecipeError('registered source owns its canonical recipe; omit --recipe')
        return build_target(tool, Namespace(**{**vars(args), 'target': recipe.id, 'backend': None, '_registry_projection': projection}))
    if not getattr(args, 'recipe', None):
        raise RecipeError('unregistered source requires --recipe FILE (typed Nix development module); see platform/fpgatool/docs/nix-development-recipes.md')
    from development_build import build
    return build(tool, args, source)
