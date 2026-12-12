"""Pure registry projection and admitted Nix target builds with replayable evidence."""
import importlib.util
from dataclasses import replace
import json
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile

from build_manifest import (Attempt, digest, file_identity, reserve_attempt,
                            sha256, source_files, source_identity)
from recipes import (RecipeError, Registry, alias_name, relative_path, validate_recipe)

STAGES = ('elaborate', 'map', 'route', 'accept', 'pack')
MACHINE_TARGET = 'fpgatool/kitchen-sink-composed'
USER_IO_TARGET = 'fpgatool/led-chaser'
MACHINE_TARGETS = frozenset({MACHINE_TARGET, USER_IO_TARGET})
MACHINE_STAGES = STAGES[1:]

def evaluated_machine(workspace, target=MACHINE_TARGET):
    if target not in MACHINE_TARGETS:
        raise RecipeError('unsupported machine target')
    system = {'x86_64': 'x86_64-linux', 'arm64': 'aarch64-linux', 'aarch64': 'aarch64-linux'}.get(platform.machine())
    attr = '.#fpgaMachines.kitchenSink.bars' if target == MACHINE_TARGET else f'.#packages.{system}.fpgatool--led-chaser--map.plan'
    return json.loads(subprocess.check_output(['nix', '--extra-experimental-features', 'nix-command flakes', '--offline', '--option', 'eval-cache', 'false', 'eval', '--read-only', '--json', attr], cwd=workspace, text=True, timeout=120))

def machine_recipe(raw, machine):
    return {k: raw[k] for k in ('id','backend','implementation','acceptance')} | {'machine': {'mode':'linked','integration':machine}}
EXPORT_BYTES = 64 * 1024**2
FLASH_EXPORT_BYTES = 512 * 1024**2
MACHINE_EXPORT_BYTES = 256 * 1024**2
RASTER_EXPORT_BYTES = 4 * 1024**3
RASTER = 'raster-engine/runtime'
TIMING_DB = 'timing-database'
DB_BINARY = 'chipdb-xc7a50t.bin'
DB_ALIAS = 'xc7a35tcpg236.bin'
DB_AUDIT = 'timing-audit.json'
FLASH_TARGETS = frozenset('examples/flash-' + name for name in (
    'spi-read', 'spi-write', 'dspi-read', 'qspi-read', 'qspi-write'))
PARITY_OPENXC7 = frozenset(f"tests/regression-suite/pypeline-parity-{mode}" for mode in ("auto", "registers"))
PARITY_TARGETS = PARITY_OPENXC7 | {target + "-vivado" for target in PARITY_OPENXC7}
STANDARD_TARGETS = FLASH_TARGETS | PARITY_OPENXC7 | frozenset({
    'examples/blink', 'examples/vga-480p-bars', 'examples/vga-600p-bars',
    'examples/vga-720p-bars', 'examples/vga-1080p-bars',
    'fpgatool/mouse-demo', 'fpgatool/uart-echo',
})
SUPPORTED = STANDARD_TARGETS | MACHINE_TARGETS | {RASTER}

def stages_for(target):
    if target in MACHINE_TARGETS:
        return MACHINE_STAGES
    return (('prepare',) + STAGES) if target == RASTER else STAGES

def evidence_stages(target):
    return stages_for(target) + ((TIMING_DB,) if target == RASTER else ())


def entry_for(raw):
    design = raw['design']
    if 'prepare' in design:
        generated = Path(design['prepare']['generated_entry'])
        return (Path('tools/fpgatool/build') / generated.parent / 'runtime' / generated.name).as_posix()
    return design['entry']
# Round each copied file/directory conservatively and allow extra filesystem
# metadata, atomic manifest replacement, and verification scratch entries.
ALLOCATION_UNIT = 64 * 1024
MANIFEST_MARGIN = 16 * 1024**2


def allocation_bound(size, entries=1):
    if type(size) is not int or type(entries) is not int or size < 0 or entries < 1:
        raise RecipeError('invalid retained evidence allocation estimate')
    return size + entries * 2 * ALLOCATION_UNIT


def retained_check(admission, directory, required=0):
    from nix_execution import MARGIN
    # Keep the adapter's diagnostic margin in addition to all planned writes.
    # The same Admission instance spans guest realization and host publication.
    admission.reservation.check_scratch(directory, required + MANIFEST_MARGIN + MARGIN)
    return admission.check(required + MANIFEST_MARGIN + MARGIN)


def discover(workspace):
    """Evaluate only ordinary modules against the locally available pinned lib.

    No flake fetch, source-store copy, derivation instantiation or eval cache.
    Nix registrations are the sole source of target intent.
    """
    from nix_boards import BoardError, evaluate
    try:
        projection = evaluate(workspace, '''{ inherit boards; targets = import (root + "/nix/targets") {
          lib = import (root + "/nix/lib") { inherit lib; };
        }; }''')
    except BoardError as exc:
        raise RecipeError(str(exc)) from exc
    raw = projection['targets']
    return validate_projection(workspace, raw, projection['boards']), raw


def check_flake_registry(workspace, expected):
    """Check the actual Git-backed flake without a recursive path: snapshot."""
    try:
        result = subprocess.run(
            ['nix', '--extra-experimental-features', 'nix-command flakes',
             '--offline', '--option', 'eval-cache', 'false', 'eval', '--read-only',
             '--json', '.#fpgaTargets'],
            cwd=workspace, text=True, capture_output=True, timeout=60, check=True)
        actual = json.loads(result.stdout)
    except subprocess.CalledProcessError as exc:
        raise RecipeError('Git-backed Nix registry evaluation failed. Ensure new Nix files are Git-visible (git add -N).\n' + (exc.stderr or '').strip()) from exc
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise RecipeError(f'Git-backed Nix registry evaluation failed: {exc}') from exc
    if actual != expected:
        raise RecipeError('Git-backed flake registry differs from the working-tree module registry; check untracked Nix files and target registrations')
    return actual


def registration_path(workspace, owner, name):
    """Canonical authored module, including explicitly grouped examples."""
    root = workspace / 'nix/targets' / owner
    if owner == 'tests' and name == 'uart-text-capture':
        return root / name / 'default.nix'
    if owner == 'examples' and name == 'blink':
        return root / 'blink/default.nix'
    if owner == 'examples' and name == 'blink-vivado':
        return root / 'blink/blink-vivado.nix'
    if owner == 'examples' and name in {'flash-spi-read', 'flash-spi-write', 'flash-dspi-read', 'flash-qspi-read', 'flash-qspi-write'}:
        return root / 'flash-memory' / name.removeprefix('flash-') / 'default.nix'
    if owner == 'examples' and name in {'vga-480p-bars', 'vga-600p-bars', 'vga-720p-bars', 'vga-1080p-bars'}:
        return root / 'vga' / name.removeprefix('vga-').removesuffix('-bars') / 'default.nix'
    if owner == 'fpgatool' and name in {'mouse-demo', 'uart-echo'}:
        return root / name / 'default.nix'
    return root / f'{name}.nix'


def validate_projection(workspace, raw, boards=None):
    """Admit live data against its canonical, directly authored Nix module."""
    workspace = Path(workspace).resolve()
    if not isinstance(raw, dict) or not raw:
        raise RecipeError('invalid Nix registry projection')
    if boards is None:
        from nix_boards import BoardError, discover as discover_boards
        try:
            boards = discover_boards(workspace)
        except BoardError as exc:
            raise RecipeError(str(exc)) from exc
    rows = []
    for key, data in sorted(raw.items()):
        if not isinstance(key, str) or '/' not in key:
            raise RecipeError(f'invalid Nix target ID: {key}')
        owner, name = alias_name(key).rsplit('/', 1)
        root = workspace/('tools/fpgatool' if owner in ('fpgatool', 'examples', 'tests', 'tests/regression-suite') else f'projects/{owner}')
        path = registration_path(workspace, owner, name)
        if path.resolve() != path or not path.is_file():
            raise RecipeError(f'{key}: missing regular Nix registration')
        historical = root/('targets' if owner in ('fpgatool', 'examples', 'tests', 'tests/regression-suite') else 'fpga-targets')/name/'historical-reference'
        if historical.exists() or historical.is_symlink():
            raise RecipeError(f'{key}: historical target cannot be registered')
        recipe = validate_recipe(data, path, workspace, owner, name, root, boards)
        rows.append(replace(recipe, projection_sha256=digest(data)))
    return Registry(tuple(rows))


def scope(workspace, recipe):
    from targets import source_scope
    return [*source_scope(recipe), workspace/'nix', workspace/'flake.nix', workspace/'flake.lock',
            workspace/'tools/fpgatool/nix_targets.py', workspace/'tools/fpgatool/nix_execution.py',
            workspace/'tools/fpgatool/nix_developer.py', workspace/'tools/fpgatool/source_build.py']


def graph(workspace, target='examples/blink'):
    if target not in SUPPORTED:
        raise RecipeError('unsupported Nix implementation graph')
    from nix_execution import store_path
    system = {'x86_64': 'x86_64-linux', 'arm64': 'aarch64-linux', 'aarch64': 'aarch64-linux'}.get(platform.machine())
    if system is None:
        raise RecipeError('unsupported Nix host architecture')
    prefix = target.replace('/', '--')
    attrs = ' '.join(f'{stage} = p.{prefix}' + (('--bitstream' if target in MACHINE_TARGETS else '') if stage == 'pack' else '--'+stage) + ';'
                     for stage in stages_for(target))
    if target == RASTER:
        attrs += f' {TIMING_DB} = p.{prefix}--route.timingDatabase.chipdb;'
    expr = 'p: builtins.mapAttrs (_: v: { drv = v.drvPath; output = v.outPath; }) { '+attrs+' }'
    rows = json.loads(subprocess.check_output(['nix', '--extra-experimental-features', 'nix-command flakes',
        '--offline', '--option', 'eval-cache', 'false', 'eval', '--read-only', '--no-update-lock-file',
        '--json', '--apply', expr, f'.#packages.{system}'], cwd=workspace, text=True, timeout=120))
    if set(rows) != set(evidence_stages(target)):
        raise RecipeError('incomplete Nix target graph')
    for row in rows.values():
        if set(row) != {'drv', 'output'} or not store_path(row['drv']).endswith('.drv') or store_path(row['output']).endswith('.drv'):
            raise RecipeError('invalid Nix graph identity')
    return system, rows


def behavior_installable(system, target):
    if target in PARITY_OPENXC7:
        return f'.#packages.{system}.{target.replace("/", "--")}--verify-rtl'
    check = {MACHINE_TARGET: 'kitchen-sink-evidence', USER_IO_TARGET: 'user-io'}[target]
    return f'.#checks.{system}.{check}'


def behavior_graph(workspace, system, target=MACHINE_TARGET):
    from nix_execution import store_path
    row = json.loads(subprocess.check_output(['nix', '--extra-experimental-features', 'nix-command flakes', '--offline', '--option', 'eval-cache', 'false', 'eval', '--read-only', '--json', '--apply', 'v: { drv = v.drvPath; output = v.outPath; }', behavior_installable(system, target)], cwd=workspace, text=True, timeout=120))
    if set(row) != {'drv','output'} or not store_path(row['drv']).endswith('.drv') or store_path(row['output']).endswith('.drv'):
        raise RecipeError('invalid composed behavioral graph')
    return row


def verify_behavior(workspace, directory, graph_row, map_row, target=MACHINE_TARGET, *, elaboration_row=None):
    from nix_execution import store_path
    import runpy
    root = directory/'nix'
    receipt = json.loads((root/'behavior-attempt.json').read_text())
    closure = json.loads((root/'behavior-closure.log').read_text())
    if (receipt['status'] != 'passed' or receipt['cleanup'] != 'verified-absent' or receipt['derivation'] != graph_row['drv'] or receipt['outputs'] != [graph_row['output']] or receipt['closure_sha256'] != sha256(root/'behavior-closure.log') or set(receipt['closure_paths']) != set(closure)):
        raise RecipeError('invalid composed behavioral realization receipt')
    for key in ('drv','output'):
        info = closure[store_path(graph_row[key])]
        if not info['narHash'] or info['narSize'] <= 0 or (key == 'output' and info.get('deriver') != graph_row['drv']):
            raise RecipeError('missing behavioral closure identity')
    proof = root/'behavior'
    actual = subprocess.check_output(['nix','--extra-experimental-features','nix-command','hash','path','--type','sha256','--sri',str(proof)], text=True, timeout=30).strip()
    if actual != closure[graph_row['output']]['narHash']:
        raise RecipeError('exported behavioral proof NAR differs')
    if target in PARITY_OPENXC7:
        from pypeline_parity import immutable_inputs, fixture_result
        elab = root/'elaborate'
        fixture = workspace/'tools/fpgatool/toolchain/tests/pypeline-parity/check.vhd'
        expected = {'elaboration-path.txt': elaboration_row['output'],
                    'elaboration-sha256.txt': sha256(elab/'stage-manifest.json'),
                    'fixture-sha256.txt': sha256(fixture)}
        if ({p.name for p in proof.iterdir()} != set(expected) | {'verify-rtl.log'} or
                any((proof/name).read_text().strip() != value for name, value in expected.items()) or
                elaboration_row['output'] not in closure or
                elaboration_row['drv'] not in closure[graph_row['drv']]['references'] or
                closure[elaboration_row['output']]['narHash'] != nar_hash(elab)):
            raise RecipeError('parity proof does not bind the implemented elaboration and fixture')
        mode = 'parity-auto' if target.endswith('-auto') else 'parity-registers'
        _, timing = immutable_inputs(elab, mode)
        result = fixture_result((proof/'verify-rtl.log').read_text(), timing)
        return dict(result, elaboration=elaboration_row['output'],
                    elaboration_sha256=expected['elaboration-sha256.txt'],
                    fixture_sha256=expected['fixture-sha256.txt'],
                    log_sha256=sha256(proof/'verify-rtl.log'))
    if target == USER_IO_TARGET:
        link = json.loads((root/'map/link-receipt.json').read_text())
        component = link['components']['userIo']
        artifact = store_path(component['artifact'])
        if ((proof/'mapped-path.txt').read_text().strip() != artifact or artifact not in closure or
                sha256(proof/'receipt.json') != component['receiptSha256']):
            raise RecipeError('user IO behavioral proof does not bind mapped component')
        vectors = proof/'vectors.txt'
        if len(vectors.read_text().splitlines()) != 1536:
            raise RecipeError('unexpected user IO vector count')
        return {'component': artifact, 'receipt_sha256': sha256(proof/'receipt.json'),
                'vectors_sha256': sha256(vectors), 'vectors': 1536}
    inputs = json.loads((proof/'inputs.json').read_text())
    if inputs['maps']['bars'] != map_row['output'] or not set([*inputs['maps'].values(), *inputs['checks'].values(), *inputs['components'].values(), inputs['uartLinked']]) <= set(closure):
        raise RecipeError('behavioral proof closure does not bind the implemented map and test inputs')
    verifier = runpy.run_path(str(workspace/'nix/checks/verify-kitchen-sink-evidence.py'))
    return verifier['verify'](proof, root/'map')


def machine_behavior(tool, recipe, build):
    if recipe.id not in MACHINE_TARGETS or not isinstance(build,dict) or build.get('status') != 'passed':
        raise RecipeError('machine behavior requires a verified Nix build')
    from qualification import build_evidence
    path = Path(build['manifest_location'])
    _, verified = build_evidence(tool, recipe, path)
    if any(build.get(k) != v for k,v in verified.items()):
        raise RecipeError('behavioral build evidence differs from qualification')
    return verified['nix']['behavior_result']


def composed_behavior(tool, recipe, build):
    if recipe.id != MACHINE_TARGET:
        raise RecipeError('composed behavior requires a verified Nix build')
    return machine_behavior(tool, recipe, build)


def bundle_module(workspace):
    spec = importlib.util.spec_from_file_location('nix_stage_bundle', workspace/'nix/packages/implementation-bundle.py')
    module = importlib.util.module_from_spec(spec)
    # Execute the checked-in source directly: importing via SourceFileLoader
    # would create __pycache__ in the tracked Nix source tree during replay.
    source = Path(spec.origin)
    exec(compile(source.read_bytes(), str(source), 'exec'), module.__dict__)
    return module


def collect(workspace, directory, execution, graph_rows, admission, *, primary="pack", receipt_prefix="", target="examples/blink"):
    reservation = admission.reservation
    from nix_execution import provisioned_store, store_path
    from bounded_podman import machine
    record = json.loads((execution/'attempt.json').read_text())
    _, mount = provisioned_store()
    if record['workspace'] != str(workspace) or record['lease_sha256'] != reservation.owner_sha256:
        raise RecipeError('Nix execution workspace or capacity identity differs')
    if record['guest_mount'] != mount or record['derivation'] != graph_rows[primary]['drv'] or record['outputs'] != [graph_rows[primary]['output']]:
        raise RecipeError('Nix execution receipt differs from evaluated graph')
    stages = ('behavior',) if primary == 'behavior' else evidence_stages(RASTER if 'prepare' in graph_rows else MACHINE_TARGET if 'elaborate' not in graph_rows else 'examples/blink')
    if set(graph_rows) != set(stages):
        raise RecipeError('incomplete Nix evidence graph')
    paths = [mount+'/store/'+Path(store_path(graph_rows[name]['output'])).name for name in stages]
    with reservation.lock_scratch():
        retained_check(admission, directory)
        sizes = machine('du', '--apparent-size', '--count-links', '-sB1', '--', *paths, capture_output=True).stdout.splitlines()
        if len(sizes) != len(paths):
            raise RecipeError('incomplete Nix evidence export size inventory')
        bounds = []
        for path, line in zip(paths, sizes):
            size = int(line.split()[0])
            # Count every entry, not just payload bytes. GNU find emits one
            # byte per entry, independent of filenames; wc avoids large logs.
            import shlex
            count = int(machine('bash', '-o', 'pipefail', '-ec', 'find '+shlex.quote(path)+' -printf x | wc -c',
                                capture_output=True).stdout.strip())
            bounds.append(allocation_bound(size, count))
        receipts = [(execution/name, directory/'nix'/(receipt_prefix+name)) for name in ('attempt.json', 'closure.log')]
        receipt_bounds = [allocation_bound(src.stat().st_size) for src, _ in receipts]
        remaining = sum(bounds) + sum(receipt_bounds) + allocation_bound(0)
        limit = (RASTER_EXPORT_BYTES if 'prepare' in graph_rows else
                 MACHINE_EXPORT_BYTES if set(graph_rows) == set(MACHINE_STAGES) else
                 FLASH_EXPORT_BYTES if target in STANDARD_TARGETS - {'examples/blink'} else EXPORT_BYTES)
        if remaining > limit:
            raise RecipeError('Nix evidence export exceeds admitted limit')
        retained_check(admission, directory, remaining)
        for name, path, bound in zip(stages, paths, bounds):
            retained_check(admission, directory, remaining)
            dest = directory/'nix'/name
            dest.mkdir(parents=True)
            if name == TIMING_DB:
                # Retain regular files only. The expected device alias is
                # reconstructed during NAR replay, not followed on the host.
                import shlex
                machine('bash', '-ec', 'cd '+shlex.quote(path)+'; '
                        'test -L '+DB_ALIAS+'; test "$(readlink '+DB_ALIAS+')" = '+DB_BINARY+'; '
                        'test -f '+DB_BINARY+'; test ! -L '+DB_BINARY+'; '
                        'test -f '+DB_AUDIT+'; test ! -L '+DB_AUDIT+'; '
                        'test "$(find . -mindepth 1 -maxdepth 1 -printf x | wc -c)" = 3')
                machine('rsync', '-rtp', '--chmod=u+rwX', '--checksum', '--omit-dir-times', '--',
                        path+'/'+DB_BINARY, path+'/'+DB_AUDIT, str(dest)+'/', timeout=90)
            else:
                machine('rsync', '-rtp', '--chmod=u+rwX', '--checksum', '--omit-dir-times', '--', path+'/', str(dest)+'/', timeout=300 if name == 'map' and 'prepare' in graph_rows else 90)
            remaining -= bound
            retained_check(admission, directory, remaining)
        for (src, dest), bound in zip(receipts, receipt_bounds):
            retained_check(admission, directory, remaining)
            shutil.copyfile(src, dest)
            remaining -= bound
            retained_check(admission, directory, remaining)


def nar_hash(path):
    return subprocess.check_output(['nix', '--extra-experimental-features', 'nix-command',
        'hash', 'path', '--type', 'sha256', '--sri', str(path)], text=True, timeout=300).strip()


def verify_timing_database(root, graph_rows, closure, route):
    """Bind the exact corrected database and audit to the evaluated route."""
    try:
        db = graph_rows[TIMING_DB]
        route_drv = closure[graph_rows['route']['drv']]
        info = closure[db['output']]
        drv_info = closure[db['drv']]
        if (route['options']['timingModel'] != 'rfv2-corrected'
                or route['tools']['chipdb'] != db['output']
                or route['tools']['chipdbName'] != DB_ALIAS
                or db['drv'] not in route_drv['references']
                or info['deriver'] != db['drv']
                or not all(isinstance(i['narHash'], str) and i['narHash']
                           and type(i['narSize']) is int and i['narSize'] > 0
                           for i in (info, drv_info))):
            raise RecipeError('corrected timing database route dependency differs')
        directory = root/TIMING_DB
        if (directory.is_symlink() or not directory.is_dir()
                or {p.name for p in directory.iterdir()} != {DB_BINARY, DB_AUDIT}
                or any(p.is_symlink() or not p.is_file() or not p.stat().st_size
                       for p in directory.iterdir())):
            raise RecipeError('incomplete corrected timing database evidence')
        # NAR includes the exact relative alias and executable bits. Rebuild
        # only this fixed layout with hardlinks, never an arbitrary symlink.
        with tempfile.TemporaryDirectory(dir=root.parent) as temp:
            reconstructed = Path(temp)
            for name in (DB_BINARY, DB_AUDIT):
                (reconstructed/name).hardlink_to(directory/name)
            (reconstructed/DB_ALIAS).symlink_to(DB_BINARY)
            if nar_hash(reconstructed) != info['narHash']:
                raise RecipeError('corrected timing database NAR identity differs')
        audit = json.loads((directory/DB_AUDIT).read_text())
        if set(audit) != {'original', 'corrected'}:
            raise RecipeError('invalid corrected timing audit')
        for row in audit.values():
            if (set(row) != {'variants', 'arcs', 'invalid_arcs', 'invalid_pins'}
                    or any(type(row[k]) is not int for k in ('variants', 'arcs', 'invalid_arcs'))
                    or row['variants'] <= 0 or row['arcs'] <= 0
                    or not 0 <= row['invalid_arcs'] <= row['arcs']
                    or not isinstance(row['invalid_pins'], list)
                    or len(row['invalid_pins']) != row['invalid_arcs']
                    or any(not isinstance(pair, list) or len(pair) != 2
                           or any(not isinstance(pin, str) or not pin for pin in pair)
                           for pair in row['invalid_pins'])):
                raise RecipeError('invalid corrected timing audit')
        if audit['corrected']['invalid_arcs'] != 0:
            raise RecipeError('invalid corrected timing audit')
        return {'model': 'rfv2-corrected', 'drv': db['drv'], 'output': db['output'],
                'narHash': info['narHash'], 'narSize': info['narSize'],
                'alias': {'path': DB_ALIAS, 'target': DB_BINARY},
                'files': [file_identity(directory/name, root.parent) for name in (DB_BINARY, DB_AUDIT)]}
    except (KeyError, TypeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        if isinstance(exc, RecipeError):
            raise
        raise RecipeError('invalid corrected timing database evidence') from exc


def verify(workspace, directory, recipe, raw, graph_rows, system, part, machine=None):
    """Replay the existing stage ABI and native implementation gate on exported evidence."""
    from implementation import generic_route_acceptance, check_recipe_device
    from nix_execution import store_path
    bundle = bundle_module(workspace)
    root = directory/'nix'
    read = bundle.load
    machine_build = recipe.id in MACHINE_TARGETS
    stages = stages_for(recipe.id)
    if recipe.id not in SUPPORTED or set(graph_rows) != set(evidence_stages(recipe.id)) or (machine_build != (machine is not None)):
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
    for name in stages:
        row = graph_rows[name]
        for key in ('drv', 'output'):
            info = closure[store_path(row[key])]
            if not info['narHash'] or info['narSize'] <= 0 or (key == 'output' and info.get('deriver') != row['drv']):
                raise RecipeError('missing Nix closure identity')
        actual_nar = subprocess.check_output(['nix', '--extra-experimental-features', 'nix-command',
            'hash', 'path', '--type', 'sha256', '--sri', str(root/name)], text=True, timeout=300 if recipe.id == RASTER else 30).strip()
        if actual_nar != closure[row['output']]['narHash']:
            raise RecipeError('exported Nix bundle NAR identity differs')
        if name == 'prepare':
            continue
        manifests[name] = bundle.verify(root/name, name, part)
        if manifests[name]['system'] != system:
            raise RecipeError('Nix stage system mismatch')
    if recipe.implementation.timing_model == 'rfv2-corrected':
        verify_timing_database(root, graph_rows, closure, manifests['route'])
    for name, prior in ([('route', 'map')] if machine_build else [('map', 'elaborate'), ('route', 'map')]):
        if manifests[name]['inputs']['upstream'] != link(prior):
            raise RecipeError('Nix stage handoff mismatch')
    report = read(root/'accept/acceptance.json')
    acceptance_raw = machine_recipe(raw, machine) if machine_build else raw
    raw_bytes = json.dumps(acceptance_raw, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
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
    if (manifests['route']['options']['pinAudit'] != bool(recipe.implementation.verify or {'flash-pins', 'standard-pins'}.intersection(recipe.acceptance.checks)) or
            manifests['route']['options']['seed'] != expected['seed'] or
            manifests['route']['options']['timingModel'] != recipe.implementation.timing_model):
        raise RecipeError('Nix route options differ from recipe')
    from transforms import config_for
    if manifests['map']['options'] != json.loads(json.dumps(config_for(recipe.implementation))):
        raise RecipeError('Nix mapped options differ from recipe')
    constraint_stages = ('map', 'route') if machine_build else ('elaborate', 'map', 'route')
    for filename in ('pins.xdc', 'clocks.py', 'clocks.json'):
        if len({sha256(root/name/filename) for name in constraint_stages}) != 1:
            raise RecipeError('Nix constraints handoff differs')
    if machine_build:
        if machine != evaluated_machine(workspace, recipe.id) or machine != read(root/'map/integration.json'):
            raise RecipeError('evaluated machine differs from mapped integration')
        link_receipt = read(root/'map/link-receipt.json')
        if link_receipt['components'] != manifests['map']['inputs']['components']:
            raise RecipeError('component evidence differs from map receipt')
        for component in link_receipt['components'].values():
            info = closure[store_path(component['artifact'])]
            if not info['narHash'] or info['narSize'] <= 0:
                raise RecipeError('component absent from realized Nix closure')
    else:
        options = manifests['elaborate']['options']
        if (options['entry'] != entry_for(raw) or options['board'] != recipe.board or options['synthesis'] != recipe.implementation.synthesis or options['fixedElaboration'] != recipe.implementation.fixed_elaboration):
            raise RecipeError('Nix elaboration options differ from recipe')
        source = manifests['elaborate']['inputs']['source']
        if source['sha256'] != digest(source['files']):
            raise RecipeError('invalid Nix elaboration source digest')
        if recipe.id == RASTER:
            prepared = root/'prepare'
            receipt = read(prepared/'preparation-receipt.json')
            actual = {p.relative_to(prepared).as_posix(): sha256(p) for p in prepared.rglob('*') if p.is_file()}
            if (manifests['elaborate'].get('preparation') != {'storePath': graph_rows['prepare']['output']}
                    or receipt['schema'] != 1 or receipt['stage'] != 'prepare' or receipt['entry'] != entry_for(raw)
                    or receipt['scene'] != 'runtime-only' or receipt['font'] != 'runtime-only'
                    or actual != source['files'] or receipt['outputs'] != {k:v for k,v in actual.items() if k != 'preparation-receipt.json'}
                    or any(sha256(workspace/relative_path(name)) != value for name,value in receipt['inputs'].items())):
                raise RecipeError('Nix prepared raster source differs')
            for original, staged in [('projects/font/exports/Anana-Regular-v2.bin', 'fonts/Anana-Regular-v2.bin'),
                                     ('projects/raster-engine/scene-font-metrics.json', 'scene-font-metrics.json')]:
                if receipt['inputs'][original] != actual[(Path(entry_for(raw)).parent/staged).as_posix()]:
                    raise RecipeError('Nix staged font input differs')
        else:
            from nix_boards import discover as discover_boards
            board = discover_boards(workspace)[recipe.board]
            expected_files = set(raw['design']['inputs']) | {'tools/fpgatool/' + board['backend']['constraints']}
            if set(source['files']) != expected_files or any(sha256(workspace/relative_path(name)) != value for name,value in source['files'].items()):
                raise RecipeError('Nix elaboration source differs from exact declared checkout inputs')
        compiler = manifests['elaborate']['tools']['compilerIdentity']
        lock = json.loads((workspace/'flake.lock').read_text())['nodes']['pipelinec']['locked']
        if compiler['rev'] != lock['rev'] or compiler['narHash'] != lock['narHash'] or compiler['profile'] != 'board':
            raise RecipeError('Nix compiler identity differs from lock')
    with tempfile.TemporaryDirectory(dir=directory) as temp:
        native = Path(temp); top = native/'pipelinec/top'; top.mkdir(parents=True)
        for src,dst in [('map/netlist.json',top/'top.json'), ('route/routed.json',top/'routed.json'),
                        ('route/reports/timing.json',top/'timing.json'), ('route/reports/route.log',native/'route.log')]:
            dst.hardlink_to(root/src)
        from transforms import evidence_files
        for relative in evidence_files(recipe.implementation):
            (native/relative).hardlink_to(root/'map/reports/mapping'/Path(relative).name)
        if recipe.implementation.verify or {'flash-pins', 'standard-pins'}.intersection(recipe.acceptance.checks):
            (top/'package_pins.csv').hardlink_to(root/'route/reports/package_pins.csv')
        if 'flash-pins' in recipe.acceptance.checks:
            (top/'top.fasm').hardlink_to(root/'route/top.fasm')
        metrics = generic_route_acceptance(native, recipe)
    if machine_build:
        # Reuse the actual immutable-stage pin/link acceptance verifier.
        path = workspace/'nix/checks/verify-blink-implementation.py'
        import runpy
        import sys
        old = sys.dont_write_bytecode
        try:
            sys.dont_write_bytecode = True
            verifier = runpy.run_path(str(path))
        finally:
            sys.dont_write_bytecode = old
        metrics['machine'] = verifier['check_machine_pins'](root/'map', root/'route', acceptance_raw['machine'])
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
    from build_guard import build_guard
    if getattr(args, 'capacity_owner_sha256', None) is not None:
        return _build(tool, args)
    with build_guard(tool.ROOT.parent.parent):
        return _build(tool, args)


def _build(tool, args):
    from targets import effective_options
    from nix_execution import Admission, run_build
    workspace = tool.ROOT.parent.parent
    registry, projections = discover(workspace)
    recipe = registry.resolve(args.target)
    from vivado_nix import TARGETS
    if recipe.id in TARGETS and args.board == recipe.board and not getattr(args, 'backend', None):
        from vivado_nix import build as build_private
        return build_private(tool, args, recipe, projections[recipe.id])
    backend = getattr(args, 'backend', None)
    compatible_backend = backend is None or (recipe.id in (MACHINE_TARGETS | STANDARD_TARGETS) and backend == 'openxc7' and getattr(args, 'engine', 'legacy') == 'legacy')
    if recipe.id not in SUPPORTED or args.board != recipe.board or not compatible_backend:
        raise RecipeError('Nix implementation is currently available only for supported named Basys 3 OpenXC7 and Vivado targets')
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
            from storage_reclaim import prepare_admission
            if isinstance(getattr(args, 'capacity_owner_sha256', None), str) and type(getattr(args, 'peak_bytes', None)) is int:
                args.capacity_owner_sha256 = prepare_admission(workspace, args.capacity_owner_sha256, args.peak_bytes)
            from build_guard import current_guard
            from nix_execution import active_admission
            admission = (active_admission(workspace) if current_guard() is not None else
                         Admission(workspace, getattr(args, 'capacity_owner_sha256', None), getattr(args, 'peak_bytes', None)))
            admission.begin()
            if current_guard() is not None:
                from nix_developer import start_machine, evaluate
                with admission.reservation.lock_scratch():
                    start_machine(admission, directory)
                    import nix_execution as nx
                    nx.verify_machine_connection()
                    if nx.podman_json('ps', '--format', 'json'):
                        raise ValueError('running containers prevent exclusive build execution')
                    # Materialize the selected derivation for bounded transfer to Linux.
                    prefix = recipe.id.replace('/', '--')
                    attr = prefix + ('--bitstream' if recipe.id in MACHINE_TARGETS else '')
                    _, drv = evaluate(workspace, f'.#packages.x86_64-linux.{attr}', directory, admission)
                    system, rows = graph(workspace, recipe.id)
                    if rows['pack']['drv'] != drv:
                        raise RecipeError('materialized derivation differs from target graph')
                    if recipe.id in MACHINE_TARGETS | PARITY_OPENXC7:
                        # Separate directory: evaluation logs must never overwrite pack evidence.
                        proof = directory/'behavior-evaluation'; proof.mkdir()
                        _, proof_drv = evaluate(workspace, behavior_installable(system, recipe.id), proof, admission)
                        if behavior_graph(workspace, system, recipe.id)['drv'] != proof_drv:
                            raise RecipeError('materialized behavioral derivation differs')
                    return admission, (system, rows)
            return admission, graph(workspace, recipe.id)
        admission, (system, rows) = attempt.stage('nix-evaluate', evaluate)
        raw = projections[recipe.id]
        attempt.data['nix'] = {'system': system, 'graph': rows, 'projection': raw, 'projection_sha256': digest(raw)}
        machine = evaluated_machine(workspace, recipe.id) if recipe.id in MACHINE_TARGETS else None
        if machine is not None:
            attempt.data['nix']['machine'] = machine
            attempt.data['nix']['machine_sha256'] = digest(machine)
        attempt.write()
        from build_guard import current_guard
        from nix_developer import prepare_transfer
        transfer = {'prepare': prepare_transfer, 'live_logs': True} if current_guard() is not None else {}
        execution = attempt.stage('nix-realize', lambda: run_build(workspace, admission.reservation.owner_sha256,
                                  rows['pack']['drv'], admission.peak, admission=admission,
                                  **transfer, **({'profile': 'raster', 'seconds': 3600} if recipe.id == RASTER else {})))
        attempt.data['nix']['execution'] = str(execution.relative_to(workspace))
        attempt.write()
        def export():
            collect(workspace, directory, execution, rows, admission, target=recipe.id)
            if recipe.id in MACHINE_TARGETS | PARITY_OPENXC7:
                proof_graph = behavior_graph(workspace, system, recipe.id)
                proof_execution = run_build(workspace, admission.reservation.owner_sha256, proof_graph['drv'], admission.peak, admission=admission, **transfer)
                collect(workspace, directory, proof_execution, {'behavior':proof_graph}, admission, primary='behavior', receipt_prefix='behavior-')
                attempt.data['nix']['behavior_graph'] = proof_graph
                attempt.data['nix']['behavior_result'] = verify_behavior(workspace, directory, proof_graph, rows['map'], recipe.id, elaboration_row=rows.get('elaborate'))
        attempt.stage('nix-export', export)
        with admission.reservation.lock_scratch():
            retained_check(admission, directory)
            metrics, bit = attempt.stage('acceptance', lambda: verify(workspace, directory, recipe, raw, rows, system, attempt.data['options']['device']['part'], machine))
        if machine is None:
            compiler = json.loads((directory/'nix/elaborate/stage-manifest.json').read_text())['tools']['compilerIdentity']
            attempt.data['toolchain']['pipelinec_revision'] = compiler['rev']
            attempt.data['toolchain']['nix_compiler_identity'] = compiler
        if recipe.implementation.timing_model == 'rfv2-corrected':
            attempt.data['toolchain']['timing_database'] = verify_timing_database(
                directory/'nix', rows, json.loads((directory/'nix/closure.log').read_text()),
                json.loads((directory/'nix/route/stage-manifest.json').read_text()))
        attempt.data['implementation_acceptance'] = metrics
        result = directory/bit.name
        def publish():
            if source_identity(workspace, paths) != before or graph(workspace, recipe.id) != (system, rows) or (recipe.id in MACHINE_TARGETS | PARITY_OPENXC7 and behavior_graph(workspace, system, recipe.id) != attempt.data['nix']['behavior_graph']):
                raise RecipeError('source or Nix graph changed during build')
            retained_check(admission, directory, allocation_bound(bit.stat().st_size))
            try:
                shutil.copyfile(bit, result)
                retained_check(admission, directory)
                return file_identity(result, directory)
            except BaseException:
                result.unlink(missing_ok=True)
                raise
        with admission.reservation.lock_scratch():
            attempt.data['bitstream'] = attempt.stage('verify-result', publish)
    except BaseException as exc:
        attempt.finish(exc)
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        raise tool.FPGAToolError(f'{exc}; see {attempt.path}') from exc
    attempt.finish()
    from storage_reclaim import completion
    if current_guard() is None:
        completion(workspace, admission.reservation.owner_sha256, directory)
    print(f'Built {result}', flush=True)
    return result


def qualification_evidence(tool, recipe, manifest_path, manifest, verify_file):
    """Consume the normal host attempt without claiming any physical result."""
    if recipe.backend == 'fpgatool-vivado':
        from vivado_nix import qualification_evidence as private_evidence
        return private_evidence(tool, recipe, manifest_path, manifest, verify_file)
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
            graph(workspace, recipe.id) != (nix['system'], nix['graph'])):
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
    machine = nix.get('machine')
    if recipe.id in MACHINE_TARGETS and (machine is None or nix.get('machine_sha256') != digest(machine)):
        raise RecipeError('missing evaluated machine identity')
    metrics, exported = verify(workspace, root, recipe, nix['projection'], nix['graph'], nix['system'],
                               manifest['options']['device']['part'], machine)
    if recipe.id in MACHINE_TARGETS | PARITY_OPENXC7:
        if nix.get('behavior_graph') != behavior_graph(workspace, nix['system'], recipe.id) or nix.get('behavior_result') != verify_behavior(workspace, root, nix['behavior_graph'], nix['graph']['map'], recipe.id, elaboration_row=nix['graph'].get('elaborate')):
            raise RecipeError('retained behavioral proof differs')
    if recipe.implementation.timing_model == 'rfv2-corrected':
        timing = verify_timing_database(root/'nix', nix['graph'], json.loads((root/'nix/closure.log').read_text()),
                                        json.loads((root/'nix/route/stage-manifest.json').read_text()))
        if manifest['toolchain'].get('timing_database') != timing:
            raise RecipeError('corrected timing database fingerprint differs')
    bit = verify_file(root, manifest['bitstream'])
    if (metrics != manifest['implementation_acceptance'] or bit.name != exported.name or
            manifest['bitstream'] != inventory.get(bit.name) or sha256(bit) != sha256(exported)):
        raise RecipeError('Nix published implementation evidence differs')
    if machine is None:
        compiler = json.loads((root/'nix/elaborate/stage-manifest.json').read_text())['tools']['compilerIdentity']
        if manifest['toolchain'].get('nix_compiler_identity') != compiler or manifest['toolchain'].get('pipelinec_revision') != compiler['rev']:
            raise RecipeError('Nix compiler evidence differs')
    return bit, {'manifest': file_identity(manifest_path, root), 'attempt_id': root.name,
                 'source': {k: source[k] for k in ('commit', 'dirty', 'input_sha256')},
                 'artifact': manifest['bitstream'], 'metrics': metrics,
                 'implementation_reports': reports, 'toolchain': manifest['toolchain'],
                 'options': manifest['options'], 'nix': nix}
