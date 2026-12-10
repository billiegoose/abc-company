"""Separate qualification attempts and explicit promotion of compact baselines."""
from argparse import Namespace
from dataclasses import asdict
import json
import os
from pathlib import Path
import re
import tempfile
import time
import sys
import select as io_select
import shutil

from build_manifest import (digest, file_identity, reserve_attempt, resolved_recipe,
                            sha256, source_identity, timestamp)
from qualification_checks import QualificationError, run_check, validate_evidence
import qualification_camera as camera
import qualification_physical as physical
from recipes import discover_recipes, recipe_digest
import targets


def require(condition, message):
    if not condition:
        raise QualificationError(message)


def read_json(path):
    from implementation import acceptance
    require(path.is_file() and not path.is_symlink() and path.resolve() == path.absolute(),
            f'not a regular evidence file: {path}')
    return acceptance.read_json(path)


def atomic_json(path, data):
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def verify_file(root, row):
    from recipes import relative_path
    path = root/relative_path(row['path'])
    require(path.is_file() and path.resolve() == path.absolute() and not path.is_symlink(),
            f'missing or unsafe evidence: {path}')
    require(file_identity(path, root) == row, f'evidence identity mismatch: {path}')
    return path


def parity_evidence(root, backend, mode, inventory):
    from pypeline_parity import RTL_LOG, rtl_inputs, sweep_evidence
    reports = {}

    def verified(relative):
        name = relative.as_posix()
        require(name in inventory, f'missing parity evidence: {name}')
        path = verify_file(root, inventory[name])
        reports[name] = inventory[name]
        return path

    def read(relative):
        return verified(relative).read_text()

    try:
        for relative in rtl_inputs(root, read):
            verified(relative)
        timing = sweep_evidence(root, backend, read) if mode == 'parity-auto' else {}
        latency = timing.get('mix_latency', 0)
        passes = re.findall(r'PASS: 512 cycles, discovered stages =([0-9]+)$', read(RTL_LOG), re.M)
        require(passes == [str(latency)], 'GHDL fixture and Pypeline latency evidence disagree')
    except (KeyError, TypeError, ValueError) as exc:
        raise QualificationError(f'invalid Pypeline parity evidence: {exc}') from exc
    return list(reports), timing


def build_evidence(tool, recipe, manifest_path):
    """Accept only a terminal named build for the current exact source scope."""
    from implementation import acceptance, check_recipe_device
    root = manifest_path.parent
    manifest = read_json(manifest_path)
    workspace = tool.ROOT.parent.parent
    require(manifest.get('schema') == 1 and manifest.get('status') == 'succeeded' and
            manifest.get('failure') is None and manifest.get('finished_at') and
            manifest.get('attempt_id') == root.name and manifest.get('target') == recipe.id,
            'not a successful named build for this target')
    require(manifest.get('recipe_sha256') == recipe_digest(recipe) and
            manifest.get('recipe') == resolved_recipe(recipe, workspace) and
            manifest.get('options') == targets.effective_options(recipe, tool), 'build recipe/options mismatch')
    if manifest.get('engine') == 'nix':
        from nix_targets import qualification_evidence
        return qualification_evidence(tool, recipe, manifest_path, manifest, verify_file)
    require(manifest.get('engine', 'legacy') == 'legacy', 'unknown build engine')
    current = source_identity(workspace, targets.source_scope(recipe))
    # Different clean commits may contain identical build inputs. Keep both
    # identities rather than rewriting the original attempt's source commit.
    source = manifest['source']
    require(source['input_sha256'] == digest(source['files']) == current['input_sha256'] and source['files'] == current['files'], 'build source inputs differ')
    stages = manifest.get('stages', [])
    names = {s['name'] for s in stages if s.get('status') == 'passed'}
    vivado = recipe.backend == 'fpgatool-vivado'
    vivado_runtime_logs = ()
    needed = {'source-identity', 'elaborate', 'route', 'acceptance', 'pack', 'verify-result'}
    if vivado:
        from vivado_backend import PHASES, REPORTS, implementation_evidence, phase_records
        needed.update(PHASES)
        needed.update(('nix-closure', 'stage-rtl', 'vivado-batch', 'collect-implementation'))
        image = manifest['toolchain'].get('vivado_podman_image')
        if image is None:
            needed.add('upload')  # Historical builds transferred the staged RTL.
        else:
            require(isinstance(image, str) and re.fullmatch(r'(?:sha256:)?[0-9a-f]{64}', image),
                    'invalid Vivado Podman image identity')
            needed.add('podman')
            vivado_runtime_logs = ('implement-podman.log', 'bitstream-podman.log')
    else:
        needed.add('map')
    if recipe.implementation.verify:
        needed.update(('verify-rtl', 'nix-closure'))
    needed.add('device-identity-and-publish')
    if recipe.preparation is not None:
        needed.update(('prepare', 'staged-source-identity'))
    require(needed <= names and all(s.get('status') == 'passed' for s in stages), 'incomplete build stages')
    metrics = manifest['implementation_acceptance']
    clock_free = recipe.acceptance.clock_free
    if not vivado:
        require(metrics.get('routing') == 'passed' and metrics.get('setup') == ('not-applicable' if clock_free else 'passed') and
                metrics.get('hold') == ('not-applicable' if clock_free else 'passed-modeled-paths') and
                metrics.get('hold_violations') == (None if clock_free else 0), 'incomplete timing acceptance')
        require(set(metrics['matched_clocks']) == set(dict(recipe.acceptance.clocks)) and
                metrics.get('mapped_device_resources') and metrics.get('utilization') and
                'sequential_clock_coverage' in metrics and 'detailed_timing_connectivity' in metrics,
                'incomplete implementation metrics')
    require(manifest.get('toolchain', {}).get('pins') == tool.lock_config(), 'toolchain pins differ')
    require(manifest['toolchain'].get('pipelinec_revision') == tool.lock_config()['pipelinec']['rev'] and
            manifest['toolchain'].get('pipelinec_inputs'), 'missing actual compiler identity')
    inventory = {row['path']: row for row in manifest['artifacts']}
    require(len(inventory) == len(manifest['artifacts']), 'duplicate artifact paths')
    parity_reports, compiler_timing = [], {}
    if recipe.implementation.verify:
        parity_reports, compiler_timing = parity_evidence(
            root, 'vivado' if vivado else 'openxc7', recipe.implementation.verify, inventory)
    if vivado:
        required_files = [*REPORTS, 'bitstream.log', 'bitstream.jou', *vivado_runtime_logs]
        for name in required_files:
            verify_file(root, inventory[name])
        require(phase_records((root/'phases.tsv').read_text()) ==
                [stage for stage in stages if stage['name'] in PHASES],
                'Vivado phase evidence differs')
        version = (root/'version.txt').read_text().splitlines()[0]
        require(version.startswith('Vivado v2024.2 ') and manifest['toolchain'].get('vivado') == version,
                'Vivado version evidence differs')
        board_xdc = tool.ROOT / tool.board_config(recipe.board)['backend']['constraints']
        recomputed = implementation_evidence(root, board_xdc)
    else:
        required_files = ['pipelinec/top/top.json', 'pipelinec/top/timing.json', 'pipelinec/top/routed.json', 'route.log', 'pack.log']
        if 'flash-pins' in recipe.acceptance.checks:
            required_files.extend(['pipelinec/top/package_pins.csv','pipelinec/top/top.fasm'])
        from transforms import evidence_files
        required_files += evidence_files(recipe.implementation)
        if recipe.preparation is not None:
            staged = manifest['staged_source']
            expected = recipe.preparation.generated_entry.parent / root.name
            require(staged['path'] == 'build/'+expected.as_posix() and staged == targets.staged_identity(root.parent.parent/expected), 'retained staged source differs')
            required_files.append('prepare.log')
        if recipe.implementation.verify:
            required_files.append('pipelinec/top/package_pins.csv')
        for name in required_files:
            verify_file(root, inventory[name])
        from implementation import generic_route_acceptance
        if recipe.implementation.timing_model == 'rfv2-corrected':
            require('timing-database' in names, 'missing corrected timing generation stage')
            paths = ['corrected-timingdb/chipdb-xc7a50t.bin','corrected-timingdb/timing-audit.json']
            require(manifest['toolchain'].get('timing_database') == [inventory[name] for name in paths], 'corrected timing database identity differs')
            for name in paths:
                verify_file(root, inventory[name])
            audit = read_json(root/paths[1])
            require(audit['corrected']['invalid_arcs'] == 0 and audit['corrected']['arcs'] > 0, 'invalid corrected timing audit')
            required_files += paths + ['timing-database.log']
            verify_file(root, inventory['timing-database.log'])
        recomputed = generic_route_acceptance(root, recipe)
    require(metrics == recomputed, 'implementation acceptance differs from retained evidence')
    bit = verify_file(root, manifest['bitstream'])
    require(bit.name == recipe.implementation.bitstream+'.bit' and manifest['bitstream'] in manifest['artifacts'],
            'unpublished bitstream')
    part = tool.board_config(recipe.board)['fpga']['part']
    check_recipe_device(bit, part, recipe)
    evidence = {'manifest': file_identity(manifest_path, root), 'attempt_id': root.name,
                'source': {k: source[k] for k in ('commit', 'dirty', 'input_sha256')},
                'artifact': manifest['bitstream'], 'metrics': metrics,
                'implementation_reports': [inventory[name] for name in required_files + parity_reports],
                'toolchain': manifest['toolchain'], 'options': manifest['options']}
    if compiler_timing:
        evidence['compiler_timing'] = compiler_timing
    return bit, evidence


def qualification_scope(tool, recipe):
    workspace = tool.ROOT.parent.parent
    paths = [*targets.source_scope(recipe), tool.ROOT/'tests', tool.ROOT/'simulation', tool.ROOT/'test.sh',
             tool.ROOT/'qualification.py', tool.ROOT/'qualification_checks.py', tool.ROOT/'qualification_physical.py',
             tool.ROOT/'qualification_camera.py', tool.ROOT/'qualification_external.py', tool.ROOT/'flash_qualification.py', tool.ROOT/'applepie.py']
    if recipe.owner == 'raster-engine':
        project = workspace/'projects/raster-engine'
        paths.extend(project/name for name in ('scripts', 'experiments/amber-components', 'scenes'))
        paths.extend(project.glob('*.js'))
    return paths


def identity(tool, recipe):
    return source_identity(tool.ROOT.parent.parent, qualification_scope(tool, recipe))


def compact_source(source):
    return {k: source[k] for k in ('commit', 'dirty', 'input_sha256')}


def physical_tests(recipe):
    return {test.id: {'status': 'pending', 'requirement': asdict(test),
                      'evidence_kind': test.required_evidence} for test in recipe.physical_tests}


def aggregate(rows, empty='not-applicable'):
    states = [row['status'] for row in rows]
    if not states:
        return empty
    if 'failed' in states:
        return 'failed'
    return 'passed' if all(s == 'passed' for s in states) else 'pending'


def qualify_one(tool, recipe, *, existing=None, build=True, capacity_check=lambda: None,
                capacity_owner_sha256=None, engine='legacy', peak_bytes=None, requested=None, prepare_capacity=None):
    requested = recipe.id if requested is None else requested
    require(requested == recipe.id or requested in recipe.aliases, 'qualification requested target differs')
    workspace = tool.ROOT.parent.parent
    directory = reserve_attempt(tool.BUILD_ROOT/'qualification', recipe.board, recipe.id)
    path = directory/'qualification.json'
    data = {'schema': 1, 'attempt_id': directory.name, 'target': recipe.id,
            'requested_target': requested, 'recipe_sha256': recipe_digest(recipe), 'recipe': resolved_recipe(recipe, workspace),
            'started_at': timestamp(), 'source': None, 'source_files': [], 'build': {'status': 'not-applicable' if recipe.kind == 'simulation' else 'pending'},
            'behavioral': {'status': 'pending', 'checks': {}},
            'physical': {'status': 'not-applicable' if recipe.kind == 'simulation' else 'pending', 'tests': physical_tests(recipe)}}
    # Publish an existing implementation reference before admission can reclaim
    # any ordinary attempt. The pending record is a shared consumer hold.
    if existing is not None:
        data['build']['manifest_location']=str(existing.resolve())
    atomic_json(path, data)
    try:
        if prepare_capacity is not None:
            capacity_owner_sha256=prepare_capacity()
        before = identity(tool, recipe)
        data['source'] = compact_source(before)
        data['source_files'] = before['files']
        if recipe.kind == 'board':
            try:
                if existing is None:
                    capacity_check()
                    require(build, 'no build attempt supplied')
                    bit = targets.build_target(tool, Namespace(target=requested, board=recipe.board,
                                                                capacity_owner_sha256=capacity_owner_sha256, engine=engine, peak_bytes=peak_bytes))
                    manifest = bit.parent/'build-manifest.json'
                else:
                    manifest = existing
                _, evidence = build_evidence(tool, recipe, manifest)
                data['build'] = {'status': 'passed', 'manifest_location': str(manifest), **evidence}
            except Exception as exc:
                data['build'] = {'status': 'failed', 'error': str(exc)}
            atomic_json(path,data)
        for check in recipe.qualification.checks:
            try:
                capacity_check()
                context = {'build': data['build']} if check in ('kitchen-sink-composed', 'user-io-linked') else {}
                evidence = run_check(tool, recipe, check, directory, **context)
                validate_evidence(tool, recipe, check, directory, evidence, verify_file, **context)
                row = {'status': 'passed', **evidence}
            except Exception as exc:
                row = {'status': 'failed', 'error': str(exc)}
                log = directory/(check+'.log')
                if log.is_file() and not log.is_symlink():
                    row['log'] = file_identity(log, directory)
            data['behavioral']['checks'][check] = row
            atomic_json(path, data)
        data['behavioral']['status'] = aggregate(data['behavioral']['checks'].values(), empty='not-applicable' if recipe.kind == 'board' else 'failed')
        capacity_check()
        require(identity(tool, recipe) == before, 'qualification inputs changed during execution')
    except Exception as exc:
        data['behavioral'].update(status='failed', error=str(exc))
    except BaseException:
        data['behavioral'].update(status='failed', error='qualification interrupted')
        raise
    finally:
        data['finished_at'] = timestamp()
        atomic_json(path, data)
    return path, data


def software_passed(data):
    return bool(data.get('finished_at')) and data['build']['status'] in ('passed', 'not-applicable') and data['behavioral']['status'] in ('passed', 'not-applicable')


def verify_qualification(tool, recipe, path):
    data = read_json(path)
    require(data.get('schema') == 1 and data.get('attempt_id') == path.parent.name and data.get('target') == recipe.id and software_passed(data), 'qualification software gates have not passed')
    require(data.get('requested_target', recipe.id) in (recipe.id, *recipe.aliases), 'qualification requested target differs')
    require(data['recipe_sha256'] == recipe_digest(recipe) and data['recipe'] == resolved_recipe(recipe, tool.ROOT.parent.parent), 'qualification recipe differs')
    current = identity(tool, recipe)
    require(data['source']['input_sha256'] == digest(data['source_files']) == current['input_sha256'] and data['source_files'] == current['files'], 'qualification source inputs differ')
    expected_physical = {'status': 'not-applicable' if recipe.kind == 'simulation' else 'pending', 'tests': physical_tests(recipe)}
    require(data['physical'] == json.loads(json.dumps(expected_physical)), 'software qualification cannot contain physical passes')
    checks = data['behavioral']['checks']
    require(data['behavioral']['status'] == aggregate(checks.values(), empty='not-applicable' if recipe.kind == 'board' else 'failed'), 'behavioral aggregate mismatch')
    require(set(checks) == set(recipe.qualification.checks) and all(row['status'] == 'passed' for row in checks.values()), 'incomplete behavioral evidence')
    for check, row in checks.items():
        context = {'build': data['build']} if check in ('kitchen-sink-composed', 'user-io-linked') else {}
        validate_evidence(tool, recipe, check, path.parent, row, verify_file, **context)
    if recipe.kind == 'simulation':
        require(data['build']['status'] == data['physical']['status'] == 'not-applicable' and bool(checks), 'invalid simulation qualification')
        return data, None
    require(data['build']['status'] == 'passed', 'board implementation has not passed')
    bit, evidence = build_evidence(tool, recipe, Path(data['build']['manifest_location']))
    require(all(data['build'].get(k) == v for k,v in evidence.items()), 'qualification build evidence changed')
    return data, bit


def select(registry, target, project, all_targets):
    if target:
        return [registry.resolve(target)]
    chosen = [r for r in registry.recipes if all_targets or r.owner == project]
    require(bool(chosen), 'no matching qualification targets')
    return chosen


def capacity_guard(owner_sha256):
    """Verify an operator-held lease; the owner measures and monitors capacity.

    This is not automatic host-wide accounting or a grant of a reservation.
    """
    from storage_policy import load_policy, read_capacity_owner, require_no_unresolved_nix
    require(isinstance(owner_sha256, str),
            'supply the SHA-256 of the operator-held, capacity-admitted owner.txt')
    try:
        require_no_unresolved_nix()
        read_capacity_owner(owner_sha256)
    except (OSError, ValueError) as exc:
        raise QualificationError(str(exc)) from exc
    policy = load_policy()
    require(shutil.disk_usage(Path.home()).free >= policy['minimum_host_free_bytes'], 'host free-space reserve breached')


def matrix(tool, args):
    engine = getattr(args, 'engine', 'legacy')
    recipes = select(targets.registry_for(engine), args.target, args.project, args.all_targets)
    owner = getattr(args, 'capacity_owner_sha256', None)
    capacity_guard(owner)
    def prepare_capacity():
        nonlocal owner
        from storage_policy import read_capacity_owner
        from storage_reclaim import prepare_admission
        raw,digest=read_capacity_owner(owner)
        record=json.loads(raw)
        if record.get('decision')=='maintenance-only':
            owner=prepare_admission(tool.ROOT.parent.parent,digest,record['peak_bytes'])
        capacity_guard(owner)
        return owner
    rows = []
    for recipe in recipes:
        try:
            path, result = qualify_one(tool, recipe,
                                       existing=Path(args.build_manifest).expanduser().absolute() if args.build_manifest else None,
                                       capacity_check=lambda: capacity_guard(owner), capacity_owner_sha256=owner,
                                       engine=engine, peak_bytes=getattr(args, 'peak_bytes', None),
                                       requested=args.target, prepare_capacity=prepare_capacity)
            rows.append({'target': recipe.id, 'record': str(path), 'build': result['build']['status'],
                         'behavioral': result['behavioral']['status'], 'physical': result['physical']['status'], 'ok': software_passed(result)})
        except Exception as exc:
            rows.append({'target': recipe.id, 'ok': False, 'error': str(exc)})
    directory = reserve_attempt(tool.BUILD_ROOT/'qualification-matrices', 'software', 'matrix')
    path = directory/'matrix.json'
    atomic_json(path, {'schema': 1, 'finished_at': timestamp(), 'targets': rows})
    print(json.dumps({'schema': 1, 'record': str(path), 'targets': rows}, indent=2))
    return 0 if all(row['ok'] for row in rows) else 1


def load_plan(tool, path, *, interactive, authorize_flash_register=False, confirm_firmware_review=False):
    """Preflight every explicitly authorized item before acquiring the board."""
    plan = read_json(path)
    physical.validate_authorization(plan)
    if interactive:
        require(sys.stdin.isatty(), 'interactive physical qualification requires an operator terminal')
    registry = discover_recipes()
    prepared = []
    seen = set()
    for item in plan['items']:
        record = Path(item['qualification']).expanduser().absolute()
        require(sha256(record) == item['qualification_sha256'], 'authorization qualification digest mismatch')
        recipe = registry.resolve(read_json(record)['target'])
        require(recipe.kind == 'board' and recipe.id not in seen, 'physical batch requires unique board targets')
        seen.add(recipe.id)
        data, bit = verify_qualification(tool, recipe, record)
        selected = physical.validate_authorized_target(tool,recipe,data,item,plan,authorize_flash_register=authorize_flash_register,confirm_firmware_review=confirm_firmware_review)
        prepared.append((item, recipe, record, data, bit, selected))
    return plan, prepared


def read_observation(deadline):
    """Read exactly one operator line without blocking on a partial pipe write."""
    line = bytearray()
    while len(line) < 16384:
        remaining = deadline-time.monotonic()
        if remaining <= 0 or not io_select.select([sys.stdin], [], [], remaining)[0]:
            return None
        char = os.read(sys.stdin.fileno(), 1)
        if char == b'\n':
            return line
        if not char:
            return None
        line.extend(char)
    raise QualificationError('human observation exceeds 16 KiB')


def human_observation(test, deadline, operator, started, authorized_until):
    print(f'Observe {test.id}: {test.instructions}\nExpected: {test.expected}\n'
          'Enter one JSON line with verdict (passed or failed) and observation (actual observed behavior).', flush=True)
    line = read_observation(deadline)
    if line is None:
        return {'status': 'pending', 'reason': 'operator observation not supplied before deadline'}
    if time.monotonic() >= deadline or physical.now() > authorized_until:
        return {'status':'pending','reason':'operator observation not supplied before deadline'}
    row = json.loads(line)
    require(isinstance(row,dict) and set(row) == {'verdict','observation'}, 'invalid human attestation')
    observed = physical.now()
    require(time.monotonic() <= deadline, 'human observation outside authorized session window')
    attestation = {'operator':operator,'observed_at':observed.isoformat(),'observation':row['observation'],'verdict':row['verdict']}
    physical.validate_attestation(attestation,operator,started,min(authorized_until,observed),verdict=row['verdict'])
    return {'status':row['verdict'],'attestation':attestation}


# Leave a portion of the original authorization for durable bookkeeping.
# No hardware or observation deadline is extended; small plans retain a
# proportional allowance. Reserve at most two seconds for normal cleanup.
PHYSICAL_FINALIZATION_SECONDS = 2.0


def physical_batch(tool, plan_path, *, authorized, interactive=False, authorize_flash_register=False, confirm_firmware_review=False):
    require(authorized is True, 'physical access requires --authorize-physical')
    authorization_digest = sha256(plan_path)
    plan, prepared = load_plan(tool, plan_path, interactive=interactive, authorize_flash_register=authorize_flash_register, confirm_firmware_review=confirm_firmware_review)
    require(sha256(plan_path) == authorization_digest, 'authorization plan changed during preflight')
    directory = reserve_attempt(tool.BUILD_ROOT/'physical-qualification', 'basys3', 'batch')
    path = directory/'physical.json'
    authorization_file = directory/'authorization.json'
    shutil.copyfile(plan_path, authorization_file)
    require(sha256(authorization_file) == authorization_digest and read_json(authorization_file) == plan, 'authorization plan changed during snapshot')
    result = {'schema': 1, 'attempt_id': directory.name, 'started_at': None, 'status': 'running',
              'authorization_sha256': authorization_digest, 'authorization': plan, 'authorization_file': file_identity(authorization_file,directory), 'flash_register_authorized': authorize_flash_register, 'firmware_review_confirmed': confirm_firmware_review, 'operator': plan['operator'], 'seconds': plan['seconds'],
              'initial_state': 'unknown', 'final_state': 'unchanged by runner', 'targets': []}
    atomic_json(path, result)
    try:
        scope = {'operator': plan['operator'], 'plan_sha256': result['authorization_sha256'], 'seconds': plan['seconds'],
                 'targets': [{'target': recipe.id, 'bitstream_sha256': item['bitstream_sha256'], 'tests': item['tests'],
                              'flash_register_authorization': item.get('flash_register_authorization'),
                              'board_camera': item.get('board_camera')} for item, recipe, *_ in prepared]}
        with physical.board_lease(tool.ROOT.parent.parent, scope):
            from datetime import timedelta
            started = physical.now()
            deadline = time.monotonic()+plan['seconds']
            authorized_until = started+timedelta(seconds=plan['seconds'])
            cleanup_reserve = min(PHYSICAL_FINALIZATION_SECONDS,plan['seconds']/4)
            work_deadline = deadline-cleanup_reserve
            observation_until = authorized_until-timedelta(seconds=cleanup_reserve)
            result['started_at'] = started.isoformat()
            atomic_json(path,result)
            for item, recipe, record, data, bit, selected in prepared:
                target_dir = directory/recipe.id.replace('/', '__')
                target_dir.mkdir()
                row = {'target': recipe.id, 'qualification_sha256': item['qualification_sha256'],
                       'bitstream_sha256': item['bitstream_sha256'], 'tests': physical_tests(recipe), 'status': 'pending'}
                result['targets'].append(row)
                try:
                    if time.monotonic() >= work_deadline:
                        row['reason'] = 'authorized work window exhausted; test not attempted'
                        continue
                    require(sha256(record) == item['qualification_sha256'], 'qualification changed since authorization')
                    verified_data, verified = verify_qualification(tool, recipe, record)
                    physical.validate_firmware_review(recipe, verified_data, item['qualification_sha256'], item['firmware_review'])
                    require(verified == bit, 'authorized artifact location changed')
                    # Snapshot verified bytes into the private session directory.
                    # The loader never opens an unverified mutable build path.
                    snapshot = target_dir/bit.name
                    shutil.copyfile(bit, snapshot)
                    require(sha256(snapshot) == item['bitstream_sha256'], 'artifact changed before load')
                    from implementation import check_recipe_device
                    check_recipe_device(snapshot, tool.board_config(recipe.board)['fpga']['part'], recipe)
                    # Human-only tests require an interactive session to load;
                    # an unattended batch must not unnecessarily change hardware.
                    active = [test for test in selected if test.kind == 'automated' or interactive]
                    if recipe.id in physical.FONT_TARGETS and not interactive:
                        active = []
                    if not active:
                        row['reason'] = 'human observation requires interactive physical session'
                        continue
                    if time.monotonic() >= work_deadline:
                        row['reason'] = 'authorized work window exhausted before load'
                        continue
                    result['final_state'] = 'unknown after attempted volatile configuration'
                    atomic_json(path, result)
                    row['device'] = physical.load(tool, recipe, snapshot, target_dir, plan['serial'], work_deadline)
                    row['device']['ftdi_serial'] = plan['serial']
                    row['programmed_bitstream'] = file_identity(snapshot, target_dir)
                    require(row['programmed_bitstream']['sha256'] == item['bitstream_sha256'], 'programmed bitstream snapshot changed during load')
                    if 'board_camera' in item:
                        row['loaded_at'] = camera.wall_time().isoformat()
                    result['final_state'] = {'target': recipe.id, 'bitstream_sha256': item['bitstream_sha256'], 'mode': 'volatile-sram; left running', 'flash_state': 'quad-enable configuration may have been set; asset writes not authorized' if recipe.id in physical.QUAD_ENABLE_TARGETS else 'no flash operation requested'}
                    for test in active:
                        test_row = row['tests'][test.id]
                        try:
                            if time.monotonic() >= work_deadline:
                                test_row.update(status='pending',reason='authorized work window exhausted; test not attempted')
                            elif recipe.id in physical.FONT_TARGETS and test.kind != 'automated' and row['tests']['uart-stimulus']['status'] != 'passed':
                                test_row.update(status='pending',reason='UART stimulus did not pass')
                            elif test.assertion == camera.ASSERTION:
                                evidence = camera.capture(target_dir, item['board_camera'], row, work_deadline)
                                ok = camera.validate_evidence(evidence, item['board_camera'], row, target_dir,
                                                              observation_until, verify_file)
                                test_row.update(status='passed' if ok else 'failed', assertion=evidence)
                            elif test.kind == 'automated':
                                ok, evidence = physical.run_test_assertion(recipe,test,plan['serial'], item['uart_port'], work_deadline)
                                require(type(ok) is bool and ok == physical.validate_test_assertion(recipe,test,evidence), 'UART adapter verdict contradicts assertion evidence')
                                test_row.update(status='passed' if ok else 'failed', assertion=evidence)
                            else:
                                test_row.update(human_observation(test, work_deadline, plan['operator'], started, observation_until))
                        except Exception as exc:
                            test_row.update(status='failed', error=str(exc))
                        atomic_json(path, result)
                    row['status'] = aggregate(row['tests'].values())
                except Exception as exc:
                    row.update(status='failed', error=str(exc))
                finally:
                    atomic_json(path, result)
            result['status'] = aggregate(result['targets'])
            finished = physical.now()
            result['finished_at'] = finished.isoformat()
            if finished > authorized_until or time.monotonic() > deadline:
                result.update(status='failed', error='physical session exceeded authorized duration')
            atomic_json(path, result)
    except Exception as exc:
        result.update(status='failed', error=str(exc), finished_at=timestamp())
        atomic_json(path, result)
    except BaseException:
        result.update(status='failed', error='physical session interrupted', finished_at=timestamp())
        atomic_json(path, result)
        raise
    print(json.dumps({'record': str(path), 'status': result['status'], 'targets': result['targets']}, indent=2))
    return 0 if result['status'] == 'passed' else (2 if result['status'] == 'pending' else 1)


def promote(tool, record, physical_record=None, external_records=()):
    """Explicitly create a versioned, reviewable baseline; never mutate an attempt."""
    raw = read_json(record)
    recipe = discover_recipes().resolve(raw['target'])
    data, _ = verify_qualification(tool, recipe, record)
    current = identity(tool, recipe)
    require(not current['dirty'] and not data['source']['dirty'] and current['commit'] == data['source']['commit'], 'baseline promotion requires the original clean, reconstructible checkout')
    if recipe.kind == 'board':
        require(not data['build']['source']['dirty'], 'dirty implementation cannot be promoted')
        from build_manifest import git_bytes
        require(git_bytes(tool.ROOT.parent.parent, 'cat-file', '-t', data['build']['source']['commit']).strip() == b'commit', 'build source commit not reconstructible')
    physical_status = {'status': 'not-applicable' if recipe.kind == 'simulation' else 'pending', 'tests': physical_tests(recipe)}
    if physical_record is not None:
        require(recipe.kind == 'board', 'simulation targets cannot have physical evidence')
        session = read_json(physical_record)
        plan, started, finished = physical.validate_session(session,physical_record,verify_file,read_json)
        matches = [row for row in session['targets'] if row['target'] == recipe.id and row['qualification_sha256'] == sha256(record) and row['bitstream_sha256'] == data['build']['artifact']['sha256']]
        require(len(matches) == 1, 'physical evidence does not bind this qualification and bitstream')
        row = matches[0]
        require(row['status'] != 'failed', 'cannot promote failed physical evidence')
        authorized_items = [i for i in session['authorization']['items'] if i['qualification_sha256'] == sha256(record) and i['bitstream_sha256'] == row['bitstream_sha256']]
        require(len(authorized_items) == 1, 'missing matching physical authorization')
        physical.validate_authorized_target(tool,recipe,data,authorized_items[0],plan,authorize_flash_register=session['flash_register_authorized'],confirm_firmware_review=session['firmware_review_confirmed'])
        require(physical.instant(authorized_items[0]['firmware_review']['reviewed_at']) <= started, 'firmware review must precede physical session')
        expected = physical_tests(recipe)
        require(set(row['tests']) == set(expected), 'incomplete physical test set')
        for key, test in row['tests'].items():
            require(test['requirement'] == json.loads(json.dumps(expected[key]['requirement'])) and test['evidence_kind'] == expected[key]['evidence_kind'], 'physical test requirement mismatch')
            require(test['status'] in ('passed', 'pending'), 'invalid physical test status')
            if test['status'] == 'passed':
                require(key in authorized_items[0]['tests'] and not expected[key]['requirement']['destructive'], 'physical test was not authorized by volatile session')
                if test['evidence_kind'] == 'physical-human':
                    a = test.get('attestation', {})
                    physical.validate_attestation(a,session['operator'],started,finished,verdict='passed')
                elif test['requirement']['assertion'] == camera.ASSERTION:
                    a = test.get('assertion', {})
                    target_dir = physical_record.parent/recipe.id.replace('/', '__')
                    require(started <= camera.instant(row['loaded_at']) <= finished and
                            camera.validate_evidence(a, authorized_items[0]['board_camera'], row,
                                                     target_dir, finished, verify_file),
                            'Board camera assertion did not pass')
                else:
                    a = test.get('assertion', {})
                    require(physical.validate_test_assertion(recipe,next(t for t in recipe.physical_tests if t.id == key),a), 'UART assertion did not pass')
        if recipe.id in physical.FONT_TARGETS and row['tests']['monitor-text']['status'] == 'passed':
            require(row['tests']['uart-stimulus']['status'] == 'passed', 'font inspection requires passing UART stimulus')
        require(row['status'] == aggregate(row['tests'].values()), 'physical aggregate mismatch')
        if row.get('device') is not None or any(test['status'] == 'passed' for test in row['tests'].values()):
            target_dir = physical_record.parent/recipe.id.replace('/', '__')
            physical.verify_loaded_device(tool, recipe, target_dir, row.get('device'), row.get('programmed_bitstream'),
                                          session['authorization']['serial'], data['build']['artifact'], verify_file)
        physical_status = {'status': row['status'], 'tests': row['tests'], 'device': row.get('device'),
                           'programmed_bitstream': row.get('programmed_bitstream'),
                           'session': file_identity(physical_record, physical_record.parent), 'session_id': session['attempt_id'],
                           'authorization_file': session['authorization_file'], 'authorization_sha256': session['authorization_sha256'],
                           'operator': session['operator'], 'seconds': session['seconds'], 'started_at': session['started_at'], 'finished_at': session['finished_at']}
    if external_records:
        from qualification_external import verify_external
        require(recipe.kind == 'board', 'simulation targets cannot have destructive evidence')
        seen = set()
        for external_record in external_records:
            test, evidence = verify_external(tool, recipe, data, record, external_record)
            require(test.id not in seen and physical_status['tests'][test.id]['status'] == 'pending', 'duplicate destructive test evidence')
            device = physical.device_identity(evidence['execution']['device'])
            previous = physical_status.get('device')
            require(previous is None or physical.device_identity(previous) == device, 'combined physical evidence refers to different devices')
            if previous is None:
                physical_status['device'] = device
            seen.add(test.id)
            physical_status['tests'][test.id].update(evidence)
        physical_status['status'] = aggregate(physical_status['tests'].values())
    implementation = dict(data['build'])
    implementation.pop('manifest_location', None)
    baseline = {'schema': 1, 'record_kind': 'qualification', 'target': recipe.id, 'promoted_at': timestamp(), 'recipe_sha256': data['recipe_sha256'],
                'source': data['source'], 'recipe_path': recipe.path.relative_to(tool.ROOT.parent.parent).as_posix(), 'qualification_attempt': data['attempt_id'], 'qualification_record': file_identity(record, record.parent),
                'build': implementation, 'behavioral': data['behavioral'], 'physical': physical_status}
    # Omit zero-use routed resource rows; retain actual pinned compiler identities.
    if 'metrics' in implementation:
        implementation['metrics'] = dict(implementation['metrics'])
        implementation['metrics']['utilization'] = {k:v for k,v in implementation['metrics']['utilization'].items() if v['used']}
    out = recipe.path.parent/'baselines'/f"{data['attempt_id']}.json"
    require(out.parent.resolve() == out.parent.absolute(), 'unsafe baseline directory')
    out.parent.mkdir(exist_ok=True)
    with out.open('x') as stream:
        json.dump(baseline, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write('\n')
    print(out)
    return 0


def cli(tool, command, argv):
    import argparse
    parser = argparse.ArgumentParser(prog=f'fpga {command}', description={
        'qualify': 'Run separate implementation and software/HDL qualification; never program hardware.',
        'qualify-physical': 'Execute a bounded, explicitly authorized physical qualification batch.',
        'qualify-promote': 'Create a compact checked-in baseline from verified qualification evidence.',
        'qualify-record-external': 'Record separately authorized supervised destructive evidence; never access hardware.',
    }[command])
    if command == 'qualify':
        selection = parser.add_mutually_exclusive_group(required=True)
        selection.add_argument('--target', help='target ID or alias')
        selection.add_argument('--project', help='all recipes owned by this project')
        selection.add_argument('--all', dest='all_targets', action='store_true', help='all discovered recipes')
        parser.add_argument('--capacity-owner-sha256', required=True, help='SHA-256 of operator-held shared capacity lease owner.txt; admission and monitoring are external')
        parser.add_argument('--engine', choices=('legacy', 'nix'), default='legacy')
        parser.add_argument('--peak-bytes', type=tool.positive_int, help='Nix implementation operation allocation bound')
        parser.add_argument('--build-manifest', type=Path, help='explicit successful named build for one board target; never select latest implicitly')
        args = parser.parse_args(argv)
        if args.peak_bytes is not None and (args.engine != 'nix' or args.build_manifest):
            parser.error('--peak-bytes requires a new Nix implementation build')
        if args.build_manifest and not args.target:
            parser.error('--build-manifest requires a single --target')
        if args.build_manifest and targets.registry_for(args.engine).resolve(args.target).kind != 'board':
            parser.error('--build-manifest requires a board target')
        return matrix(tool, args)
    if command == 'qualify-physical':
        parser.add_argument('--plan', required=True, type=Path, help='explicit bounded authorization JSON')
        parser.add_argument('--authorize-physical', required=True, action='store_true', help='authorize exactly the plan, including leaving volatile firmware running')
        parser.add_argument('--authorize-flash-register', action='store_true', help='separately authorize the exact raster quad-enable register operation specified in the plan')
        parser.add_argument('--confirm-firmware-review', required=True, action='store_true', help='confirm the explicit reviewed firmware identities and permitted side effects in the plan')
        parser.add_argument('--interactive', action='store_true', help='collect human observations during the board lease')
        args = parser.parse_args(argv)
        return physical_batch(tool, args.plan.expanduser().absolute(), authorized=args.authorize_physical, interactive=args.interactive, authorize_flash_register=args.authorize_flash_register, confirm_firmware_review=args.confirm_firmware_review)
    if command == 'qualify-record-external':
        from qualification_external import record_external
        parser.add_argument('--record', required=True, type=Path)
        parser.add_argument('--report', required=True, type=Path)
        parser.add_argument('--confirm-supervised-evidence', required=True, action='store_true')
        args = parser.parse_args(argv)
        return record_external(tool, args.record.expanduser().absolute(), args.report.expanduser().absolute(), confirmed=args.confirm_supervised_evidence)
    parser.add_argument('--record', required=True, type=Path)
    parser.add_argument('--physical-record', type=Path)
    parser.add_argument('--external-record', type=Path, action='append', default=[])
    args = parser.parse_args(argv)
    return promote(tool, args.record.expanduser().absolute(), args.physical_record.expanduser().absolute() if args.physical_record else None, [p.expanduser().absolute() for p in args.external_record])
