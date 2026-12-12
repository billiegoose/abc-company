"""Software checks and a simple physical qualification checklist."""
from argparse import Namespace
import json
import os
from pathlib import Path
import re
import tempfile
import sys
import shutil
import time
from contextlib import contextmanager
import fcntl

from build_manifest import (digest, file_identity, reserve_attempt, resolved_recipe,
                            sha256, source_identity, timestamp)
from qualification_checks import QualificationError, run_check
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
    from nix_targets import PARITY_TARGETS
    require(recipe.id not in PARITY_TARGETS, 'parity qualification requires a Nix build')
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
             tool.ROOT/'flash_qualification.py', tool.ROOT/'flash_write_runner.py',
             tool.ROOT/'flash_write_transport.py', tool.ROOT/'applepie.py']
    if recipe.projection_sha256 is not None or recipe.machine is not None:
        from nix_targets import scope
        paths.extend(scope(workspace, recipe))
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
    return {test.id: {'status': 'pending', 'instructions': test.instructions, 'expected': test.expected} for test in recipe.physical_tests}


def aggregate(rows, empty='not-applicable'):
    states = [row['status'] for row in rows]
    if not states:
        return empty
    if 'failed' in states:
        return 'failed'
    return 'passed' if all(s == 'passed' for s in states) else 'pending'


def qualify_one(tool, recipe, *, existing=None, build=True, capacity_check=lambda: None,
                capacity_owner_sha256=None, engine='legacy', peak_bytes=None, requested=None, prepare_capacity=None):
    from nix_targets import STANDARD_TARGETS, PARITY_TARGETS
    if recipe.kind == 'simulation' or recipe.id in (STANDARD_TARGETS - {'examples/blink'}) | PARITY_TARGETS:
        engine = 'nix'
    requested = recipe.id if requested is None else requested
    require(requested == recipe.id or requested in recipe.aliases, 'qualification requested target differs')
    directory = reserve_attempt(tool.BUILD_ROOT/'qualification', recipe.board, recipe.id)
    path = directory/'qualification.json'
    data = {'schema': 2, 'attempt_id': directory.name, 'target': recipe.id,
            'requested_target': requested, 'engine': engine, 'recipe_sha256': recipe_digest(recipe),
            'started_at': timestamp(), 'source': None, 'build': {'status': 'not-applicable' if recipe.kind == 'simulation' else 'pending'},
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
                context = {'build': data['build']} if check in ('kitchen-sink-composed', 'user-io-linked', 'parity-exact-rtl') else {}
                if check in ('uart-text-hdl-capture', 'raster-runtime-exact-hdl'):
                    context['capacity_owner_sha256'] = capacity_owner_sha256
                evidence = run_check(tool, recipe, check, directory, **context)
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
    """Check the software result and identify the exact artifact, not a new qualification."""
    data = read_json(path)
    require(data.get('schema') == 2 and data.get('attempt_id') == path.parent.name and
            data.get('target') == recipe.id and software_passed(data), 'software qualification has not passed')
    require(data.get('recipe_sha256') == recipe_digest(recipe), 'qualification recipe differs')
    require(data['source']['input_sha256'] == identity(tool, recipe)['input_sha256'], 'qualification inputs differ')
    checks = data['behavioral']['checks']
    require(set(checks) == set(recipe.qualification.checks) and all(row['status'] == 'passed' for row in checks.values()), 'incomplete behavioral checks')
    if recipe.kind == 'simulation':
        require(data.get('engine') == 'nix', 'simulation qualification requires Nix evidence')
        row = checks['uart-text-hdl-capture']
        proof = read_json(verify_file(path.parent, row['verification']))
        require(proof == row['proof'], 'capture proof differs from qualification')
        verify_file(path.parent, row['execution'])
        for item in proof['files']:
            verify_file(path.parent, item)
        from simulation.capture import verify
        require(verify(path.parent) == proof['pixels'], 'capture pixels differ from qualification')
        return data, None
    require(data['build']['status'] == 'passed', 'board implementation has not passed')
    manifest = Path(data['build']['manifest_location'])
    verify_file(manifest.parent, data['build']['manifest'])
    require(file_identity(manifest, manifest.parent) == data['build']['manifest'], 'build manifest changed')
    published = read_json(manifest)
    require(published.get('schema') == 1 and published.get('status') == 'succeeded' and
            published.get('failure') is None and published.get('finished_at') and
            published.get('target') == recipe.id and published.get('attempt_id') == manifest.parent.name,
            'not a successful named build for this target')
    require(published.get('bitstream') == data['build']['artifact'] and
            published['bitstream'] in published.get('artifacts', []),
            'checklist artifact differs from published build bitstream')
    bit = verify_file(manifest.parent, published['bitstream'])
    return data, bit


@contextmanager
def edit_record(record):
    # Serialize checklist updates without holding the FPGA lease while waiting
    # for a human response. Atomic replacement alone would lose concurrent edits.
    with record.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def observation_context(tool, record):
    data = read_json(record)
    recipe = targets.registry_for(data['engine']).resolve(data['target'])
    data, bit = verify_qualification(tool, recipe, record)
    require(bit is not None, 'simulation has no physical checklist')
    require(not data['source']['dirty'] and not data['build']['source']['dirty'],
            'qualification requires clean recorded inputs')
    require(set(data['physical']['tests']) == {test.id for test in recipe.physical_tests},
            'physical checklist differs from recipe')
    return recipe, data, bit


def update_observation(data, test_id, verdict, observation):
    require(test_id in data['physical']['tests'], 'unknown physical checklist item')
    require(verdict in ('passed', 'failed') and isinstance(observation, str) and observation.strip(),
            'provide an actual observation and verdict')
    data['physical']['tests'][test_id].update(status=verdict, observation=observation.strip())
    data['physical']['status'] = ('failed' if data['physical'].get('load', {}).get('status') == 'failed'
                                  else aggregate(data['physical']['tests'].values()))


def record_observation(tool, record, bitstream, test_id, verdict, observation):
    """Record actual supervised results; never access hardware."""
    with edit_record(record):
        recipe, data, bit = observation_context(tool, record)
        require(bitstream.is_file() and sha256(bitstream) == data['build']['artifact']['sha256'],
                'observed bitstream differs from qualified artifact')
        update_observation(data, test_id, verdict, observation)
        atomic_json(record, data)
    print(f"{test_id}: {verdict}; physical checklist: {data['physical']['status']}")
    return 0 if verdict == 'passed' else 1


def load_and_check(tool, record, serial, uart_port=None, *, authorize_flash_register=False,
                   flash_preflight=False, authorize_flash_write=None):
    """Load the recorded artifact and run its ordinary nondestructive checks.

    The command itself requests volatile configuration. APPLEPIE admission
    and separate permission for persistent effects still apply. Visual checks
    remain pending until the operator reports what actually happened.
    """
    import qualification_physical as physical
    from implementation import check_recipe_device
    with edit_record(record):
        recipe, data, bit = observation_context(tool, record)
        from flash_write_runner import TARGETS as WRITE_TARGETS
        if flash_preflight or authorize_flash_write is not None:
            require(recipe.id in WRITE_TARGETS, 'flash write options require a reviewed flash write target')
            return qualify_flash_write(tool, record, recipe, data, bit, serial, uart_port,
                preflight=flash_preflight, authorization=authorize_flash_write,
                authorize_flash_register=authorize_flash_register)
        tests = [test for test in recipe.physical_tests if not test.destructive]
        physical.validate_plan(tool, recipe, tests, serial, uart_port,
                               authorize_flash_register=authorize_flash_register,
                               flash_register_authorization=physical.QUAD_ENABLE_SCOPE if authorize_flash_register else None)
        directory = reserve_attempt(tool.BUILD_ROOT/'physical-qualification', recipe.board, recipe.id)
        snapshot = directory/bit.name
        shutil.copyfile(bit, snapshot)
        require(file_identity(snapshot, directory)['sha256'] == data['build']['artifact']['sha256'], 'bitstream changed before load')
        check_recipe_device(snapshot, tool.board_config(recipe.board)['fpga']['part'], recipe)
        started = False
        try:
            with physical.board_lease(tool.ROOT.parent.parent, {'seconds': 180, 'target': recipe.id}):
                deadline = time.monotonic() + 180
                # Admission succeeded. Invalidate the prior observations only
                # when we are about to attempt a new configuration.
                data['physical'] = {'status': 'pending', 'tests': physical_tests(recipe)}
                data['physical']['load'] = {'status': 'pending', 'artifact': file_identity(snapshot, directory), 'directory': str(directory)}
                atomic_json(record, data)
                started = True
                device = physical.load(tool, recipe, snapshot, directory, serial, deadline)
                data['physical']['load'].update(status='passed', device=device, serial=serial)
                for test in tests:
                    if test.kind == 'automated':
                        try:
                            ok, evidence = physical.run_test_assertion(recipe, test, serial, uart_port, deadline)
                            update_observation(data, test.id, 'passed' if ok else 'failed', json.dumps(evidence, sort_keys=True))
                        except Exception as exc:
                            update_observation(data, test.id, 'failed', str(exc))
        except BaseException as exc:
            if started:
                data['physical']['load'].update(status='failed', error=str(exc) or type(exc).__name__)
                data['physical']['status'] = 'failed'
            raise
        finally:
            if started:
                atomic_json(record, data)
    print(json.dumps(data['physical'], indent=2))
    return int(data['physical']['status'] == 'failed')


def qualify_flash_write(tool, record, recipe, data, bit, serial, uart_port, *,
                        preflight, authorization, authorize_flash_register):
    """Run the reviewed destructive adapter under the existing checklist lock."""
    import re
    import qualification_physical as physical
    from flash_write_runner import TARGETS, canonical, digest, execute, preflight as audit
    from flash_write_transport import Transport
    from implementation import check_recipe_device
    from flash_qualification import SCRATCH_START, SCRATCH_SIZE
    quad = recipe.id == 'examples/flash-qspi-write'
    require(recipe.id in TARGETS and recipe.board == 'basys3' and
            recipe.backend == 'fpgatool-openxc7' and data['engine'] == 'nix' and
            recipe.entry == tool.ROOT/'examples'/ (recipe.id.split('/')[-1].replace('-', '_')+'.py'),
            'unreviewed flash write implementation')
    require(preflight != (authorization is not None), 'select exactly one flash preflight or write authorization')
    require(bool(serial and re.fullmatch(r'[A-Za-z0-9_-]+', serial) and uart_port), 'explicit matching FTDI serial and UART port required')
    require(not authorize_flash_register if preflight else authorize_flash_register == quad,
            'separate CR[1] authorization required for QSPI write only; preflight is read-only')
    if not preflight:
        require(re.fullmatch(r'[0-9a-f]{64}', authorization) is not None, 'invalid flash plan authorization SHA-256')
    tests = recipe.physical_tests
    require(len(tests) == 1 and tests[0].id == 'scratch-persistence' and tests[0].kind == 'automated' and
            tests[0].assertion == 'flash-scratch-persistence' and tests[0].destructive,
            'unreviewed destructive checklist')
    require([(op.kind, op.start, op.length) for op in tests[0].operations] ==
            [('flash-erase', SCRATCH_START, SCRATCH_SIZE), ('flash-write', SCRATCH_START, SCRATCH_SIZE)],
            'unreviewed destructive flash range')
    directory = reserve_attempt(tool.BUILD_ROOT/'physical-qualification', recipe.board, recipe.id)
    snapshot = directory/bit.name
    shutil.copyfile(bit, snapshot)
    artifact = file_identity(snapshot, directory)
    require(artifact['sha256'] == data['build']['artifact']['sha256'], 'bitstream changed before flash preflight')
    check_recipe_device(snapshot, tool.board_config(recipe.board)['fpga']['part'], recipe)
    # Several independent 4 MiB readbacks are required. The broker may refuse
    # this budget; denial is not authorization to split or bypass the operation.
    seconds = 1800
    started = False
    try:
        with physical.board_lease(tool.ROOT.parent.parent, {'seconds': seconds, 'target': recipe.id,
                'flash_preflight': preflight, 'authorization_sha256': authorization,
                'artifact_sha256': artifact['sha256'], 'serial': serial}):
            transport = Transport(tool, recipe, snapshot, directory, serial, uart_port, time.monotonic()+seconds, artifact_sha256=artifact['sha256'])
            transport.validate_uart()
            if preflight:
                proposed, *_ = audit(transport, directory, recipe.id, artifact['sha256'], serial, uart_port, quad=quad)
                print(json.dumps({'directory': str(directory), 'plan': proposed, 'authorize_flash_write': digest(canonical(proposed)),
                                  'volatile_configuration': 'independent readback bridge; no application loaded'}, indent=2))
                return 0
            data['physical'] = {'status': 'pending', 'tests': physical_tests(recipe),
                'load': {'status': 'pending', 'artifact': artifact, 'directory': str(directory)}}
            atomic_json(record, data)
            started = True
            evidence = execute(transport, directory, recipe.id, artifact['sha256'], serial, uart_port,
                               quad=quad, authorization=authorization)
            data['physical']['load'].update(status='passed', device=evidence['load'], serial=serial)
            atomic_json(directory/'result.json', evidence)
            update_observation(data, 'scratch-persistence', 'passed', json.dumps(evidence, sort_keys=True))
    except BaseException as exc:
        if started:
            data['physical']['load'].update(status='failed', error=str(exc) or type(exc).__name__)
            update_observation(data, 'scratch-persistence', 'failed', str(exc) or type(exc).__name__)
            data['physical']['status'] = 'failed'
        raise
    finally:
        if started:
            atomic_json(record, data)
    print(json.dumps(data['physical'], indent=2))
    return 0


def select(registry, target, project, all_targets):
    if target:
        return [registry.resolve(target)]
    chosen = [r for r in registry.recipes if all_targets or r.owner == project]
    require(bool(chosen), 'no matching qualification targets')
    return chosen


def capacity_guard(owner_sha256):
    from build_guard import current_guard
    if current_guard() is not None:
        current_guard().check()
        return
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
    from build_guard import build_guard
    if getattr(args, 'capacity_owner_sha256', None) is not None:
        return _matrix(tool, args)
    with build_guard(tool.ROOT.parent.parent):
        return _matrix(tool, args)


def _matrix(tool, args):
    engine = getattr(args, 'engine', 'legacy')
    recipes = select(targets.registry_for(engine), args.target, args.project, args.all_targets)
    owner = getattr(args, 'capacity_owner_sha256', None)
    capacity_guard(owner)
    def prepare_capacity():
        nonlocal owner
        if owner is None:
            capacity_guard(None)
            return None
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


CLI_DESCRIPTIONS = {
    'qualify': 'Build and run software/HDL checks without accessing hardware.',
    'qualify-physical': 'Load the exact qualified bitstream and run board checks.',
    'qualify-observe': 'Record a supervised physical observation without accessing hardware.',
}


def configure_parser(parser, command, positive_int):
    if command == 'qualify':
        selection = parser.add_mutually_exclusive_group(required=True)
        selection.add_argument('--target', help='target ID or alias')
        selection.add_argument('--project', help='all recipes owned by this project')
        selection.add_argument('--all', dest='all_targets', action='store_true', help='all discovered recipes')
        parser.add_argument('--capacity-owner-sha256', required=False, metavar='SHA256', help='operator-held shared capacity lease owner digest; admission and monitoring are external')
        parser.add_argument('--engine', choices=('legacy', 'nix'), default='legacy', help='implementation engine (default: legacy)')
        parser.add_argument('--peak-bytes', type=positive_int, metavar='BYTES', help='Nix implementation operation allocation bound')
        parser.add_argument('--build-manifest', type=Path, metavar='PATH', help='explicit successful named build for one board target; never selects latest implicitly')
    elif command == 'qualify-physical':
        parser.epilog = 'Requires an APPLEPIE board lease. Flash writes require a live backup-bound plan digest and separate register permission for QSPI.'
        parser.add_argument('--record', required=True, type=Path, help='software qualification record')
        parser.add_argument('--serial', required=True, help='FTDI serial of the selected board')
        parser.add_argument('--uart-port', help='matching UART device for automated UART checks')
        parser.add_argument('--authorize-flash-register', action='store_true', help='permit conditional quad-enable update only')
        flash = parser.add_mutually_exclusive_group()
        flash.add_argument('--flash-preflight', action='store_true', help='read-only independent backup and exact write plan for a flash write target')
        flash.add_argument('--authorize-flash-write', metavar='PLAN_SHA256', help='execute only the reviewed live backup-bound write and restore plan')
    else:
        parser.add_argument('--record', required=True, type=Path, help='qualification record to update')
        parser.add_argument('--bitstream', required=True, type=Path, help='exact file used for the physical test')
        parser.add_argument('--test', required=True, help='physical checklist item ID')
        parser.add_argument('--verdict', required=True, choices=('passed', 'failed'), help='observed outcome')
        parser.add_argument('--observation', required=True, help='actual operator observation or measured result')


def run_cli(tool, command, args, parser):
    if command == 'qualify':
        if args.peak_bytes is not None and (args.engine != 'nix' or args.build_manifest):
            parser.error('--peak-bytes requires a new Nix implementation build')
        if args.build_manifest and not args.target:
            parser.error('--build-manifest requires a single --target')
        if args.build_manifest and targets.registry_for(args.engine).resolve(args.target).kind != 'board':
            parser.error('--build-manifest requires a board target')
        return matrix(tool, args)
    if command == 'qualify-physical':
        return load_and_check(tool, args.record.expanduser().absolute(), args.serial, args.uart_port,
                              authorize_flash_register=args.authorize_flash_register,
                              flash_preflight=args.flash_preflight, authorize_flash_write=args.authorize_flash_write)
    return record_observation(tool, args.record.expanduser().absolute(), args.bitstream.expanduser().absolute(),
                              args.test, args.verdict, args.observation)


def cli(tool, command, argv):
    import argparse
    parser = argparse.ArgumentParser(prog=f'fpga {command}', description=CLI_DESCRIPTIONS[command], allow_abbrev=False)
    configure_parser(parser, command, tool.positive_int)
    return run_cli(tool, command, parser.parse_args(argv), parser)
