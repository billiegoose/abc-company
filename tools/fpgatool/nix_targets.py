"""Explicit Nix target migration: pure registry projection and admitted Blink build."""
import importlib.util
import json
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import tomllib

from build_manifest import (Attempt, digest, file_identity, reserve_attempt,
                            sha256, source_files, source_identity)
from recipes import (RecipeError, Registry, relative_path, token, validate_recipe)

STAGES = ('elaborate', 'map', 'route', 'accept', 'pack')
EXPORT_BYTES = 64 * 1024**2


def discover(workspace):
    """Evaluate only ordinary modules against the locally available pinned lib.

    No flake fetch, source-store copy, derivation instantiation or eval cache.
    TOML is a migration equivalence reference, never a fallback registry.
    """
    lock = json.loads((workspace/'flake.lock').read_text())
    nar = lock['nodes']['nixpkgs']['locked']['narHash']
    pinned = Path(subprocess.check_output(['nix-store', '--print-fixed-path', '--recursive',
                                           'sha256', nar, 'source'], text=True, timeout=15).strip())
    if not (pinned/'lib/default.nix').is_file():
        raise RecipeError('pinned nixpkgs library unavailable locally; provision separately')
    expr = ('let lib = import (builtins.toPath '+json.dumps(str(pinned/'lib'))+'); '
            'fpga = import (builtins.toPath '+json.dumps(str(workspace/'nix/lib'))+') { inherit lib; }; '
            'in import (builtins.toPath '+json.dumps(str(workspace/'nix/targets'))+') { lib = fpga; }')
    raw = json.loads(subprocess.check_output(['nix', '--extra-experimental-features', 'nix-command', '--offline', '--option', 'eval-cache', 'false', 'eval', '--read-only', '--impure',
                                              '--json', '--expr', expr], text=True, timeout=60))
    if not isinstance(raw, dict) or not raw:
        raise RecipeError('invalid Nix registry projection')
    rows, names = [], set()
    for key, data in sorted(raw.items()):
        owner, name = key.split('/')
        token(owner); token(name)
        root = workspace/('tools/fpgatool' if owner == 'fpgatool' else f'projects/{owner}')
        path = root/('targets' if owner == 'fpgatool' else 'fpga-targets')/name/'target.toml'
        if not path.is_file() or path.resolve() != path:
            raise RecipeError(f'{key}: missing regular legacy equivalence reference')
        if data != tomllib.loads(path.read_text()):
            raise RecipeError(f'{key}: Nix/legacy migration reference differs')
        recipe = validate_recipe(data, path, workspace, owner, name, root)
        for alias in (recipe.id, *recipe.aliases):
            if alias in names:
                raise RecipeError(f'duplicate target ID or alias: {alias}')
            names.add(alias)
        rows.append(recipe)
    from recipes import discover_recipes
    if {r.id for r in rows} != {r.id for r in discover_recipes(workspace).recipes}:
        raise RecipeError('Nix registry does not cover the legacy migration references')
    return Registry(tuple(rows)), raw


def scope(workspace, recipe):
    from targets import source_scope
    return [*source_scope(recipe), workspace/'nix', workspace/'flake.nix', workspace/'flake.lock',
            workspace/'projects/raster-engine/fpga-targets/runtime/module.nix',
            workspace/'tools/fpgatool/nix_targets.py', workspace/'tools/fpgatool/nix_execution.py']


def graph(workspace):
    from nix_execution import store_path
    system = {'x86_64': 'x86_64-linux', 'arm64': 'aarch64-linux', 'aarch64': 'aarch64-linux'}.get(platform.machine())
    if system is None:
        raise RecipeError('unsupported Nix host architecture')
    expr = ('p: builtins.mapAttrs (_: v: { drv = v.drvPath; output = v.outPath; }) { '
            'elaborate = p.fpgatool--blink--elaborate; map = p.fpgatool--blink--map; '
            'route = p.fpgatool--blink--route; accept = p.fpgatool--blink--accept; pack = p.fpgatool--blink; }')
    rows = json.loads(subprocess.check_output(['nix', '--extra-experimental-features', 'nix-command flakes',
        '--offline', '--option', 'eval-cache', 'false', 'eval', '--read-only', '--no-update-lock-file',
        '--json', '--apply', expr, f'.#packages.{system}'], cwd=workspace, text=True, timeout=120))
    if set(rows) != set(STAGES):
        raise RecipeError('incomplete Nix Blink graph')
    for row in rows.values():
        if set(row) != {'drv', 'output'} or not store_path(row['drv']).endswith('.drv') or store_path(row['output']).endswith('.drv'):
            raise RecipeError('invalid Nix graph identity')
    return system, rows


def bundle_module(workspace):
    spec = importlib.util.spec_from_file_location('nix_stage_bundle', workspace/'nix/packages/implementation-bundle.py')
    module = importlib.util.module_from_spec(spec)
    # Execute the checked-in source directly: importing via SourceFileLoader
    # would create __pycache__ in the tracked Nix source tree during replay.
    source = Path(spec.origin)
    exec(compile(source.read_bytes(), str(source), 'exec'), module.__dict__)
    return module


def collect(workspace, directory, execution, graph_rows, reservation):
    from nix_execution import provisioned_store, store_path
    from bounded_podman import machine
    record = json.loads((execution/'attempt.json').read_text())
    _, mount = provisioned_store()
    if record['workspace'] != str(workspace) or record['lease_sha256'] != reservation.owner_sha256:
        raise RecipeError('Nix execution workspace or capacity identity differs')
    if record['guest_mount'] != mount or record['derivation'] != graph_rows['pack']['drv'] or record['outputs'] != [graph_rows['pack']['output']]:
        raise RecipeError('Nix execution receipt differs from evaluated graph')
    paths = [mount+'/store/'+Path(store_path(graph_rows[name]['output'])).name for name in STAGES]
    with reservation.lock_scratch():
        reservation.check_scratch(directory, EXPORT_BYTES)
        sizes = machine('du', '--apparent-size', '--count-links', '-sB1', '--', *paths, capture_output=True).stdout.splitlines()
        if len(sizes) != len(paths) or sum(int(line.split()[0]) for line in sizes) > EXPORT_BYTES:
            raise RecipeError('Nix evidence export exceeds admitted limit')
        for name, path in zip(STAGES, paths):
            dest = directory/'nix'/name
            dest.mkdir(parents=True)
            machine('rsync', '-rtp', '--chmod=u+rwX', '--checksum', '--omit-dir-times', '--', path+'/', str(dest)+'/', timeout=90)
        for name in ('attempt.json', 'closure.log'):
            shutil.copyfile(execution/name, directory/'nix'/name)
        reservation.check_scratch(directory, 0)


def verify(workspace, directory, recipe, raw, graph_rows, system, part):
    """Replay the existing stage ABI and native implementation gate on exported evidence."""
    from implementation import generic_route_acceptance, check_recipe_device
    from nix_execution import store_path
    bundle = bundle_module(workspace)
    root = directory/'nix'
    read = bundle.load
    if recipe.id != 'fpgatool/blink' or set(graph_rows) != set(STAGES):
        raise RecipeError('unsupported Nix implementation graph')
    record = read(root/'attempt.json'); closure = read(root/'closure.log')
    if (record['status'] != 'passed' or record['cleanup'] != 'verified-absent' or
            record['closure_sha256'] != sha256(root/'closure.log') or
            record['derivation'] != graph_rows['pack']['drv'] or record['outputs'] != [graph_rows['pack']['output']] or
            set(record['closure_paths']) != set(closure)):
        raise RecipeError('invalid Nix realization receipt')
    manifests = {}
    def link(name):
        return {'storePath': graph_rows[name]['output'], 'manifestSha256': sha256(root/name/'stage-manifest.json')}
    for name in STAGES:
        row = graph_rows[name]
        for key in ('drv', 'output'):
            info = closure[store_path(row[key])]
            if not info['narHash'] or info['narSize'] <= 0 or (key == 'output' and info.get('deriver') != row['drv']):
                raise RecipeError('missing Nix closure identity')
        actual_nar = subprocess.check_output(['nix', '--extra-experimental-features', 'nix-command',
            'hash', 'path', '--type', 'sha256', '--sri', str(root/name)], text=True, timeout=30).strip()
        if actual_nar != closure[row['output']]['narHash']:
            raise RecipeError('exported Nix bundle NAR identity differs')
        manifests[name] = bundle.verify(root/name, name, part)
        if manifests[name]['system'] != system:
            raise RecipeError('Nix stage system mismatch')
    for name, prior in [('map', 'elaborate'), ('route', 'map')]:
        if manifests[name]['inputs']['upstream'] != link(prior):
            raise RecipeError('Nix stage handoff mismatch')
    report = read(root/'accept/acceptance.json')
    raw_bytes = json.dumps(raw, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
    import hashlib
    expected = {'schema': 1, 'stage': 'accept', 'status': 'passed', 'device': part,
                'recipe_sha256': hashlib.sha256(raw_bytes).hexdigest(), 'seed': recipe.implementation.seed or 1,
                'mapped': graph_rows['map']['output'], 'routed': graph_rows['route']['output'],
                'mapped_manifest_sha256': link('map')['manifestSha256'], 'route_manifest_sha256': link('route')['manifestSha256'],
                'fasm_sha256': sha256(root/'route/top.fasm')}
    if (any(report.get(k) != v for k,v in expected.items()) or manifests['accept']['inputs'] != dict(mapped=link('map'), routed=link('route')) or
            manifests['pack']['inputs'] != dict(mapped=link('map'), routed=link('route'), accepted=dict(link('accept'), acceptanceSha256=sha256(root/'accept/acceptance.json'))) or
            sha256(root/'pack/acceptance.json') != sha256(root/'accept/acceptance.json')):
        raise RecipeError('Nix acceptance does not bind recipe and packing inputs')
    options = manifests['elaborate']['options']
    if (options['entry'] != raw['design']['entry'] or options['board'] != recipe.board or
            options['synthesis'] != recipe.implementation.synthesis or
            options['fixedElaboration'] != recipe.implementation.fixed_elaboration or
            manifests['route']['options']['seed'] != expected['seed'] or
            manifests['route']['options']['timingModel'] != recipe.implementation.timing_model):
        raise RecipeError('Nix implementation options differ from recipe')
    from transforms import config_for
    if manifests['map']['options'] != json.loads(json.dumps(config_for(recipe.implementation))):
        raise RecipeError('Nix mapped options differ from recipe')
    for filename in ('pins.xdc', 'clocks.py', 'clocks.json'):
        if len({sha256(root/name/filename) for name in ('elaborate', 'map', 'route')}) != 1:
            raise RecipeError('Nix constraints handoff differs')
    source = manifests['elaborate']['inputs']['source']
    if source['sha256'] != digest(source['files']) or any(sha256(workspace/relative_path(name)) != value for name,value in source['files'].items()):
        raise RecipeError('Nix elaboration source differs from checkout')
    compiler = manifests['elaborate']['tools']['compilerIdentity']
    lock = json.loads((workspace/'flake.lock').read_text())['nodes']['pipelinec']['locked']
    if compiler['rev'] != lock['rev'] or compiler['narHash'] != lock['narHash'] or compiler['profile'] != 'board':
        raise RecipeError('Nix compiler identity differs from lock')
    with tempfile.TemporaryDirectory(dir=directory) as temp:
        native = Path(temp); top = native/'pipelinec/top'; top.mkdir(parents=True)
        for src,dst in [('map/netlist.json',top/'top.json'), ('route/routed.json',top/'routed.json'),
                        ('route/reports/timing.json',top/'timing.json'), ('route/reports/route.log',native/'route.log')]:
            dst.hardlink_to(root/src)
        metrics = generic_route_acceptance(native, recipe)
    if metrics != report['evidence']:
        raise RecipeError('Nix implementation acceptance replay differs')
    bit = root/'pack'/f'{recipe.implementation.bitstream}.bit'
    identity = read(root/'pack/bitstream-identity.json')
    if (identity['bitstreamSha256'] != sha256(bit) or identity['bitstreamBytes'] != bit.stat().st_size or
            identity['device'] != part or identity['deviceIdentity'] != 'passed' or identity['physicalQualification'] != 'not-performed'):
        raise RecipeError('Nix bitstream identity differs')
    check_recipe_device(bit, part, recipe)
    return metrics, bit


def build(tool, args):
    from targets import effective_options
    from nix_execution import Admission, run_build
    workspace = tool.ROOT.parent.parent
    registry, projections = discover(workspace)
    recipe = registry.resolve(args.target)
    if recipe.id != 'fpgatool/blink' or args.board != recipe.board or getattr(args, 'backend', None):
        raise RecipeError('Nix implementation is currently available only for the named Basys 3 OpenXC7 Blink target')
    directory = reserve_attempt(tool.BUILD_ROOT, recipe.board, recipe.id)
    attempt = Attempt(directory, workspace, recipe, args.target, effective_options(recipe, tool))
    attempt.data['engine'] = 'nix'
    try:
        paths = scope(workspace, recipe)
        before = attempt.stage('source-identity', lambda: source_identity(workspace, paths))
        attempt.data['source'] = before
        attempt.data['toolchain']['pins'] = tool.lock_config()
        attempt.data['qualification']['fixtures'] = source_files(workspace, recipe.qualification.fixtures)
        def evaluate():
            if before['dirty']:
                raise RecipeError('Nix named builds currently require a clean tracked worktree')
            admission = Admission(workspace, getattr(args, 'capacity_owner_sha256', None), getattr(args, 'peak_bytes', None))
            return admission, graph(workspace)
        admission, (system, rows) = attempt.stage('nix-evaluate', evaluate)
        raw = projections[recipe.id]
        attempt.data['nix'] = {'system': system, 'graph': rows, 'projection': raw, 'projection_sha256': digest(raw)}
        attempt.write()
        execution = attempt.stage('nix-realize', lambda: run_build(workspace, admission.reservation.owner_sha256,
                                  rows['pack']['drv'], admission.peak))
        attempt.data['nix']['execution'] = str(execution.relative_to(workspace))
        attempt.write()
        attempt.stage('nix-export', lambda: collect(workspace, directory, execution, rows, admission.reservation))
        with admission.reservation.lock_scratch():
            admission.reservation.check_scratch(directory, 0)
            metrics, bit = attempt.stage('acceptance', lambda: verify(workspace, directory, recipe, raw, rows, system, attempt.data['options']['device']['part']))
        compiler = json.loads((directory/'nix/elaborate/stage-manifest.json').read_text())['tools']['compilerIdentity']
        attempt.data['toolchain']['pipelinec_revision'] = compiler['rev']
        attempt.data['toolchain']['nix_compiler_identity'] = compiler
        attempt.data['implementation_acceptance'] = metrics
        result = directory/bit.name
        def publish():
            if source_identity(workspace, paths) != before or graph(workspace) != (system, rows):
                raise RecipeError('source or Nix graph changed during build')
            admission.reservation.check_scratch(directory, bit.stat().st_size)
            shutil.copyfile(bit, result)
            return file_identity(result, directory)
        with admission.reservation.lock_scratch():
            attempt.data['bitstream'] = attempt.stage('verify-result', publish)
    except BaseException as exc:
        attempt.finish(exc)
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        raise tool.FPGAToolError(f'{exc}; see {attempt.path}') from exc
    attempt.finish()
    print(f'Built {result}', flush=True)
    return result


def qualification_evidence(tool, recipe, manifest_path, manifest, verify_file):
    """Consume the normal host attempt without claiming any physical result."""
    workspace = tool.ROOT.parent.parent
    root = manifest_path.parent
    current = source_identity(workspace, scope(workspace, recipe))
    source = manifest['source']
    nix = manifest['nix']
    _, projections = discover(workspace)
    if (source['files'] != current['files'] or source['input_sha256'] != digest(source['files']) or
            source['input_sha256'] != current['input_sha256'] or
            nix['projection'] != projections[recipe.id] or nix['projection_sha256'] != digest(nix['projection']) or
            manifest['toolchain']['pins'] != tool.lock_config() or
            graph(workspace) != (nix['system'], nix['graph'])):
        raise RecipeError('Nix build inputs or evaluated graph differ')
    stages = manifest['stages']
    if ([stage['name'] for stage in stages] != ['source-identity', 'nix-evaluate', 'nix-realize', 'nix-export', 'acceptance', 'verify-result'] or
            any(stage['status'] != 'passed' for stage in stages)):
        raise RecipeError('incomplete Nix build stages')
    inventory = {row['path']: row for row in manifest['artifacts']}
    if len(inventory) != len(manifest['artifacts']):
        raise RecipeError('duplicate Nix build artifact paths')
    reports = [row for name, row in inventory.items() if name.startswith('nix/')]
    actual = {p.relative_to(root).as_posix() for p in (root/'nix').rglob('*') if p.is_file() or p.is_symlink()}
    if actual != {row['path'] for row in reports}:
        raise RecipeError('Nix retained artifact inventory differs')
    for row in reports:
        verify_file(root, row)
    metrics, exported = verify(workspace, root, recipe, nix['projection'], nix['graph'], nix['system'],
                               manifest['options']['device']['part'])
    bit = verify_file(root, manifest['bitstream'])
    if (metrics != manifest['implementation_acceptance'] or bit.name != exported.name or
            manifest['bitstream'] != inventory.get(bit.name) or sha256(bit) != sha256(exported)):
        raise RecipeError('Nix published implementation evidence differs')
    compiler = json.loads((root/'nix/elaborate/stage-manifest.json').read_text())['tools']['compilerIdentity']
    if manifest['toolchain'].get('nix_compiler_identity') != compiler or manifest['toolchain'].get('pipelinec_revision') != compiler['rev']:
        raise RecipeError('Nix compiler evidence differs')
    return bit, {'manifest': file_identity(manifest_path, root), 'attempt_id': root.name,
                 'source': {k: source[k] for k in ('commit', 'dirty', 'input_sha256')},
                 'artifact': manifest['bitstream'], 'metrics': metrics,
                 'implementation_reports': reports, 'toolchain': manifest['toolchain'],
                 'options': manifest['options'], 'nix': nix}
