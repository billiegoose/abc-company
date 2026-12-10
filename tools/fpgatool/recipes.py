"""Versioned, data-only FPGA target recipes. Discovery never executes code."""
from __future__ import annotations

from dataclasses import dataclass
import math
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
import tomllib

WORKSPACE = Path(__file__).resolve().parent.parent.parent
TOKEN = re.compile(r'[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z')
OUTPUT = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]*\Z')
BOARD_BACKENDS = frozenset({'fpgatool-openxc7', 'fpgatool-vivado'})
SIM_BACKENDS = frozenset({'fpgatool-hdl', 'fpgatool-python'})
CHECKS = frozenset({'flash-pins', 'memory-pins', 'bram-transform-projection', 'bram-transform-retention'})
RASTER_CLOCKS = (('clk_148p5', 148.5), ('clk_74p25', 74.25), ('jtag_drck', 12.0), ('jtag_update', 12.0))
PRIVATE_PATH_COMPONENTS = frozenset({'build', 'out', '.cache', '__pycache__', '.fpgatool', '.git', '.venv', 'node_modules', '.pgc', '.todos', '.migration-backups'})


class RecipeError(ValueError):
    """An invalid or ambiguous recipe, never a reason to fall back."""


def fail(message):
    raise RecipeError(message)


def table(value, required, optional=()):
    if not isinstance(value, dict):
        fail('expected a table')
    unknown = value.keys() - set(required) - set(optional)
    missing = set(required) - value.keys()
    if unknown:
        fail(f'unknown fields: {", ".join(sorted(unknown))}')
    if missing:
        fail(f'missing fields: {", ".join(sorted(missing))}')
    return value


def string(value):
    if not isinstance(value, str) or not value.strip() or value != value.strip() or any(ord(c) < 32 for c in value):
        fail('expected a nonempty string without surrounding whitespace or control characters')
    return value


def token(value):
    if not TOKEN.fullmatch(string(value)):
        fail(f'invalid identifier: {value!r}')
    return value


def alias_name(value):
    # A spelling always names a canonical recipe directly, never another alias.
    parts = string(value).split('/')
    if len(parts) not in (1, 2):
        fail(f'invalid alias: {value!r}')
    return '/'.join(token(part) for part in parts)


def choice(value, allowed):
    if string(value) not in allowed:
        fail(f'unsupported value {value!r}; expected one of {", ".join(sorted(allowed))}')
    return value


def boolean(value):
    if type(value) is not bool:
        fail('expected a boolean')
    return value


def integer(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        fail(f'expected integer in [{minimum}, {maximum}]')
    return value


def array(value, parse, *, nonempty=False):
    if not isinstance(value, list) or (nonempty and not value):
        fail('expected an array' + (' with at least one item' if nonempty else ''))
    return tuple(parse(item) for item in value)


def unique(items):
    if len(set(items)) != len(items):
        fail('duplicate array entries')
    return items


def relative_path(value):
    value = string(value)
    path = PurePosixPath(value)
    if (path.is_absolute() or '\\' in value or ':' in value or
            any(part in ('', '.', '..') for part in value.split('/'))):
        fail(f'invalid repository-relative path: {value!r}')
    return path


def existing_path(workspace, value, *, file=False):
    path = workspace / relative_path(value)
    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        fail(f'path does not resolve: {value!r}: {exc}')
    if not resolved.is_relative_to(workspace):
        fail(f'path escapes workspace: {value!r}')
    if not (resolved.is_file() or (not file and resolved.is_dir())):
        fail(f'not a {"file" if file else "file or directory"}: {value!r}')
    # Build/cache state is not a portable recipe input.
    for candidate in (path, resolved):
        if any(part in PRIVATE_PATH_COMPONENTS
               for part in candidate.relative_to(workspace).parts):
            fail(f'generated or private state is not a recipe input: {value!r}')
    return path


@dataclass(frozen=True)
class Preparation:
    script: Path
    generated_entry: PurePosixPath


@dataclass(frozen=True)
class Implementation:
    synthesis: str
    bitstream: str
    seed: int | None
    transforms: tuple[str, ...]
    timing_model: str
    verify: str | None = None
    padding_names: tuple[str, ...] = ()
    padding_marked_names: tuple[str, ...] = ()
    padding_count: int | None = None
    buffer_parity: bool = False
    fixed_elaboration: bool = False


@dataclass(frozen=True)
class Acceptance:
    max_hold_violations: int
    require_device_id: bool
    clocks: tuple[tuple[str, float], ...]
    checks: tuple[str, ...]
    clock_free: bool


@dataclass(frozen=True)
class PhysicalOperation:
    kind: str
    start: int
    length: int
    effect: str


@dataclass(frozen=True)
class PhysicalTest:
    id: str
    kind: str
    instructions: str
    expected: str
    assertion: str | None
    destructive: bool
    operations: tuple[PhysicalOperation, ...]

    @property
    def required_evidence(self):
        # Deliberately no simulation alternative, even for identical frames.
        return 'physical-automated' if self.kind == 'automated' else 'physical-human'


@dataclass(frozen=True)
class Qualification:
    checks: tuple[str, ...]
    fixtures: tuple[Path, ...]
    references: tuple[Path, ...]


@dataclass(frozen=True)
class Recipe:
    schema: int
    id: str
    aliases: tuple[str, ...]
    owner: str
    path: Path
    kind: str
    classification: str
    board: str
    backend: str
    entry: Path | None
    inputs: tuple[Path, ...]
    preparation: Preparation | None
    implementation: Implementation | None
    acceptance: Acceptance | None
    qualification: Qualification
    physical_tests: tuple[PhysicalTest, ...]
    machine: str | None = None
    projection_sha256: str | None = None


def parse_implementation(raw, backend):
    data = table(raw, ('synthesis', 'bitstream'), ('route', 'transforms', 'timing_model', 'verify', 'padding', 'buffer_parity', 'fixed_elaboration'))
    synthesis = choice(data['synthesis'], {'auto-pipelined', 'explicit-registers'})
    bitstream = string(data['bitstream'])
    if not OUTPUT.fullmatch(bitstream):
        fail('bitstream must be a filename stem, not a path')
    transforms = unique(array(data.get('transforms', []), lambda v: choice(v, {'pad-bram-data-lanes', 'normalize-xc7', 'buffer-bram-inputs'})))
    timing_model = choice(data.get('timing_model', 'pinned-default'), {'pinned-default', 'rfv2-corrected'})
    seed = None
    verify = choice(data['verify'], {'parity-registers', 'parity-auto'}) if 'verify' in data else None
    if verify and (transforms or timing_model != 'pinned-default' or
                   synthesis != ('explicit-registers' if verify == 'parity-registers' else 'auto-pipelined')):
        fail('parity verification requires the pinned default timing model and matching synthesis mode')
    if backend == 'fpgatool-vivado':
        if set(data) - {'synthesis', 'bitstream', 'verify'}:
            fail('Vivado uses its own route, transform and timing defaults')
    else:
        if timing_model == 'rfv2-corrected' and synthesis != 'explicit-registers':
            fail('rfv2-corrected generic implementation requires explicit-registers synthesis')
        if 'route' in data:
            route = table(data['route'], ('seed',))
            seed = integer(route['seed'], 1, 2**31 - 1)
    order = ('pad-bram-data-lanes', 'normalize-xc7', 'buffer-bram-inputs')
    if transforms != tuple(name for name in order if name in transforms):
        fail('transforms must follow pre-memory-map then post-map order')
    if 'buffer-bram-inputs' in transforms and 'normalize-xc7' not in transforms:
        fail('BRAM buffering requires normalize-xc7')
    if ('pad-bram-data-lanes' in transforms) != ('padding' in data):
        fail('padding transform requires explicit memory selection and count')
    names, marked, count = (), (), None
    if 'padding' in data:
        padding = table(data['padding'], ('names', 'count'), ('marked_names',))
        names = unique(array(padding['names'], string))
        marked = unique(array(padding.get('marked_names', []), string))
        count = integer(padding['count'], 1, 2**31 - 1)
        if not names and not marked:
            fail('padding requires at least one memory selector')
    parity = boolean(data.get('buffer_parity', False))
    if 'buffer_parity' in data and 'buffer-bram-inputs' not in transforms:
        fail('buffer_parity requires BRAM buffering')
    fixed = boolean(data.get('fixed_elaboration', False))
    if fixed and (backend != 'fpgatool-openxc7' or synthesis != 'explicit-registers' or verify):
        fail('fixed_elaboration requires unverified explicit-registers OpenXC7 synthesis')
    return Implementation(synthesis, bitstream, seed, transforms, timing_model, verify, names, marked, count, parity, fixed)


def parse_acceptance(raw, implementation):
    data = table(raw, ('max_hold_violations', 'require_device_id', 'clocks'), ('checks', 'clock_free'))
    integer(data['max_hold_violations'], 0, 0)
    if not boolean(data['require_device_id']):
        fail('board acceptance requires device identity')
    clocks = data['clocks']
    clock_free = boolean(data.get('clock_free', False))
    if not isinstance(clocks, dict) or (not clocks and not clock_free):
        fail('board acceptance requires at least one clock role or explicit clock_free classification')
    if clock_free and (clocks or implementation.synthesis != 'explicit-registers'):
        fail('clock_free requires explicit-registers synthesis and empty clocks')
    for name, mhz in clocks.items():
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]*', name):
            fail(f'invalid clock role: {name!r}')
        if type(mhz) not in (int, float) or not 0 < mhz <= 1e6 or not math.isfinite(mhz):
            fail(f'invalid clock frequency for {name}')
    checks = unique(array(data.get('checks', []), lambda v: choice(v, CHECKS)))
    transform_checks = {'bram-transform-projection', 'bram-transform-retention'}
    if ('buffer-bram-inputs' in implementation.transforms) != transform_checks.issubset(checks):
        fail('BRAM buffering requires both projection and retention checks')
    if 'buffer-bram-inputs' not in implementation.transforms and transform_checks.intersection(checks):
        fail('BRAM transform checks require a BRAM transform')
    return Acceptance(0, True, tuple(sorted(clocks.items())), checks, clock_free)


def parse_physical(raw, board_config):
    data = table(raw, ('tests',))

    def operation(raw):
        op = table(raw, ('kind', 'start', 'length', 'effect'))
        kind = choice(op['kind'], {'flash-write', 'flash-erase'})
        flash = board_config.get('flash', {})
        if not {'user_data_offset', 'size_bytes', 'erase_block_bytes'} <= flash.keys():
            fail('board has no supported user flash region')
        start = integer(op['start'], flash['user_data_offset'], flash['size_bytes'] - 1)
        length = integer(op['length'], 1, flash['size_bytes'] - start)
        if kind == 'flash-erase' and (start % flash['erase_block_bytes'] or length % flash['erase_block_bytes']):
            fail('flash-erase permission must cover whole erase blocks')
        return PhysicalOperation(kind, start, length, string(op['effect']))

    def test(raw):
        item = table(raw, ('id', 'kind', 'instructions', 'expected', 'destructive'), ('assertion', 'operations'))
        kind = choice(item['kind'], {'automated', 'manual', 'vga'})
        assertion = token(item['assertion']) if 'assertion' in item else None
        if (kind == 'automated') != (assertion is not None):
            fail('only automated physical tests require an assertion identifier')
        destructive = boolean(item['destructive'])
        operations = unique(array(item.get('operations', []), operation))
        if destructive != bool(operations):
            fail('destructive physical tests require explicit operation scopes; nondestructive tests cannot declare them')
        return PhysicalTest(token(item['id']), kind, string(item['instructions']), string(item['expected']),
                            assertion, destructive, operations)

    tests = array(data['tests'], test, nonempty=True)
    unique(tuple(item.id for item in tests))
    return tests


def read_recipe(path, workspace, owner, name, owner_root):
    try:
        return _read_recipe(path, workspace, owner, name, owner_root)
    except (RecipeError, OSError, ValueError, RuntimeError) as exc:
        raise RecipeError(f'{path}: {exc}') from exc


def _read_recipe(path, workspace, owner, name, owner_root):
    if path.is_symlink() or not path.is_file():
        fail('target recipe must be a regular, non-symlink file')
    if path.name == 'target.json':
        module = path.with_name('target.nix')
        if module.is_symlink() or not module.is_file():
            fail('typed target projection requires a regular target.nix source')
        def unique_pairs(pairs):
            data = {}
            for key, value in pairs:
                if key in data:
                    fail(f'duplicate projection field: {key}')
                data[key] = value
            return data
        data = json.loads(path.read_text(), object_pairs_hook=unique_pairs)
    else:
        with path.open('rb') as stream:
            data = tomllib.load(stream)
    return _validate_recipe(data, path, workspace, owner, name, owner_root)


def validate_recipe(data, path, workspace, owner, name, owner_root):
    """Validate a decoded v1 recipe projection with the same gates as TOML.

    The caller supplies the recipe's provenance path and expected owner/name,
    independently of the untrusted projection. No adapter is executed.
    """
    try:
        return _validate_recipe(data, path, workspace, owner, name, owner_root)
    except (RecipeError, OSError, ValueError, RuntimeError) as exc:
        raise RecipeError(f'{path}: {exc}') from exc


def _validate_recipe(data, path, workspace, owner, name, owner_root):
    table(data, ('schema', 'id', 'kind', 'class', 'board', 'backend', 'design', 'qualification'),
          ('aliases', 'implementation', 'acceptance', 'physical'))
    integer(data['schema'], 1, 1)
    token(owner)
    token(name)
    target_id = string(data['id'])
    if target_id != f'{owner}/{name}':
        fail(f'id must match the owning project and directory: {owner}/{name}')
    aliases = unique(array(data.get('aliases', []), alias_name))
    kind = choice(data['kind'], {'board', 'simulation'})
    classification = choice(data['class'], {'maintained', 'candidate', 'experimental'})
    board = token(data['board'])
    board_path = existing_path(workspace, f'tools/fpgatool/boards/{board}.toml', file=True)
    with board_path.open('rb') as stream:
        board_config = tomllib.load(stream)
    backend = choice(data['backend'], BOARD_BACKENDS if kind == 'board' else SIM_BACKENDS)
    if board_config.get('backend', {}).get('type') != 'pipelinec-openxc7':
        fail('unsupported board/backend combination')
    if backend != 'fpgatool-openxc7' and board != 'basys3':
        fail(f'{backend} supports basys3 only')
    design = table(data['design'], ('inputs',), ('entry', 'prepare', 'machine'))
    if len(set(design) & {'entry', 'prepare', 'machine'}) != 1:
        fail('design requires exactly one direct entry, preparation script or machine')
    inputs = unique(array(design['inputs'], lambda v: existing_path(workspace, v), nonempty=True))
    unique(tuple(item.resolve() for item in inputs))
    entry = None
    preparation = None
    machine = None
    if 'entry' in design:
        entry = existing_path(workspace, design['entry'], file=True)
        if entry.suffix != '.py' or not any(entry.resolve().is_relative_to(p.resolve()) for p in inputs):
            fail('direct entry must be a Python source covered by design.inputs')
    elif 'machine' in design:
        machine = token(design['machine'])
        if (target_id, machine) not in {('fpgatool/kitchen-sink-composed', 'kitchen-sink-bars'), ('fpgatool/led-chaser', 'user-io')} or (kind, board, backend) != ('board', 'basys3', 'fpgatool-openxc7'):
            fail('unsupported machine target')
    else:
        prep = table(design['prepare'], ('script', 'generated_entry'))
        script = existing_path(workspace, prep['script'], file=True)
        if (script.suffix != '.py' or script.resolve() != script or
                not script.is_relative_to(owner_root) or
                not any(script.is_relative_to(p) for p in inputs)):
            fail('preparation script must be a non-symlink Python file owned by the target project and covered by design.inputs')
        generated = relative_path(prep['generated_entry'])
        if generated.suffix != '.py':
            fail('generated entry must be a Python source')
        preparation = Preparation(script, generated)
    implementation = acceptance = None
    physical_tests = ()
    if kind == 'board':
        for field in ('implementation', 'acceptance', 'physical'):
            if field not in data:
                fail(f'board target requires {field}')
        implementation = parse_implementation(data['implementation'], backend)
        acceptance = parse_acceptance(data['acceptance'], implementation)
        physical_tests = parse_physical(data['physical'], board_config)
        if implementation.verify and (preparation is not None or board != 'basys3' or
                                      dict(acceptance.clocks) != {'board': 100.0}):
            fail('parity verification requires direct Basys 3 source and the single 100 MHz board clock')
        if backend == 'fpgatool-vivado' and acceptance.checks:
            fail('Vivado does not expose OpenXC7 structural checks')
        if 'memory-pins' in acceptance.checks and target_id != 'raster-engine/runtime':
            fail('memory-pins is the reviewed raster runtime structural contract')
        if target_id == 'raster-engine/runtime':
            if (backend != 'fpgatool-openxc7' or preparation is None or
                    'memory-pins' not in acceptance.checks or
                    implementation.transforms != ('pad-bram-data-lanes', 'normalize-xc7', 'buffer-bram-inputs') or
                    not implementation.fixed_elaboration or not implementation.buffer_parity or implementation.timing_model != 'rfv2-corrected' or
                    implementation.seed is None):
                fail('raster runtime requires its reviewed preparation, transforms, corrected timing and memory-pins acceptance')
            if dict(acceptance.clocks) != dict(RASTER_CLOCKS):
                fail('raster runtime requires pixel 148.5 MHz, renderer 74.25 MHz, JTAG DRCK 12 MHz and JTAG UPDATE 12 MHz clock roles')
        if backend == 'fpgatool-openxc7' and implementation.timing_model == 'rfv2-corrected':
            if board != 'basys3' or acceptance.clock_free:
                fail('corrected timing requires a clocked Basys 3 target')
    elif {'implementation', 'acceptance', 'physical'}.intersection(data):
        fail('simulation recipes cannot declare board implementation, acceptance or physical tests')
    qual = table(data['qualification'], ('checks',), ('fixtures', 'references'))
    qualification = Qualification(unique(array(qual['checks'], token)),
        unique(array(qual.get('fixtures', []), lambda v: existing_path(workspace, v, file=True))),
        unique(array(qual.get('references', []), lambda v: existing_path(workspace, v, file=True))))
    return Recipe(1, target_id, aliases, owner, path, kind, classification, board, backend,
                  entry, inputs, preparation, implementation, acceptance, qualification, physical_tests, machine)


@dataclass(frozen=True)
class Registry:
    recipes: tuple[Recipe, ...]

    def __post_init__(self):
        names = [name for recipe in self.recipes for name in (recipe.id, *recipe.aliases)]
        if len(names) != len(set(names)):
            fail("duplicate target ID or alias")

    @property
    def names(self):
        return tuple(sorted(name for recipe in self.recipes for name in (recipe.id, *recipe.aliases)))

    def resolve(self, name):
        for recipe in self.recipes:
            if name == recipe.id or name in recipe.aliases:
                return recipe
        fail(f'unknown target: {name}')


def discover_historical_recipes(workspace=WORKSPACE):
    """Read frozen data recipes for migration tests and historical interpretation only."""
    workspace = Path(workspace).resolve()
    tool = workspace / 'tools/fpgatool'
    projects = workspace / 'projects'
    roots = [('fpgatool', tool, tool / 'targets')]
    if projects.is_symlink() or tool.resolve() != tool:
        fail('discovery roots must not be symlinks')
    if projects.is_dir():
        for project in sorted(projects.iterdir()):
            if project.name.startswith('.') or not project.is_dir():
                continue
            root = project / 'fpga-targets'
            if root.exists() or root.is_symlink():
                if project.is_symlink():
                    fail(f'project discovery root is a symlink: {project}')
                roots.append((project.name, project, root))
    recipes = []
    names = {}
    for owner, owner_root, root in roots:
        if root.is_symlink():
            fail(f'target discovery root is a symlink: {root}')
        if not root.exists():
            continue
        if not root.is_dir():
            fail(f'target discovery root is not a directory: {root}')
        for directory in sorted(root.iterdir()):
            if directory.name.startswith('.'):
                continue
            if directory.is_symlink():
                fail(f'symlink in target discovery root: {directory}')
            if not directory.is_dir():
                continue
            # Retired recipes remain at their original provenance paths for historical replay.
            # An explicit marker excludes them from current target selection, not from evidence retention.
            retired = directory / 'historical-reference'
            if retired.exists() or retired.is_symlink():
                if retired.is_symlink() or not retired.is_file() or retired.read_text() != 'historical-only\n':
                    fail(f'invalid historical target marker: {retired}')
                continue
            legacy = directory / 'target.toml'
            projection = directory / 'target.json'
            module = directory / 'target.nix'
            typed = projection.exists() or projection.is_symlink()
            if typed and (legacy.exists() or legacy.is_symlink()):
                fail(f'ambiguous typed and legacy target definitions: {directory}')
            recipe = read_recipe(projection if typed else legacy, workspace, owner, directory.name, owner_root)
            for name in (recipe.id, *recipe.aliases):
                if name in names:
                    fail(f'duplicate target ID or alias {name!r}: {names[name]} and {recipe.path}')
                names[name] = recipe.path
            recipes.append(recipe)
    return Registry(tuple(sorted(recipes, key=lambda recipe: recipe.id)))


def discover_recipes(workspace=WORKSPACE):
    """Evaluate the explicit live Nix registry, with no data-recipe fallback."""
    from nix_targets import discover
    return discover(Path(workspace).resolve())[0]


def recipe_digest(recipe):
    """Hash the evaluated recipe for live targets, original bytes for historical data."""
    if recipe.projection_sha256 is not None:
        return recipe.projection_sha256
    with recipe.path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def preparation_command(registry, selected, *, trusted, attempt):
    """Return argv only for an explicitly selected and caller-trusted recipe.

    Trust is a runner decision, never a self-authorizing TOML field. The script
    is ordinary host Python, not sandboxed. Listing/validation cannot run it.
    """
    recipe = registry.resolve(selected)
    if recipe.preparation is None:
        return None
    if trusted is not True:
        fail(f'preparation requires explicit trust: {recipe.id}')
    if not isinstance(attempt, str) or not attempt.isidentifier():
        fail('invalid preparation attempt identifier')
    return [sys.executable, str(recipe.preparation.script), attempt]
