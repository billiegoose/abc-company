"""Software checks and a simple physical qualification checklist."""
from argparse import Namespace
import json
import os
from pathlib import Path
import re
import tempfile
import shutil
import time
from contextlib import contextmanager
import fcntl

from build_manifest import (file_identity, reserve_attempt, resolved_recipe,
                            sha256, source_identity, timestamp)
from qualification_checks import QualificationError, run_check
from recipes import recipe_digest
from nix_targets import discover, scope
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
    """Accept a terminal named build after semantic graph and artifact replay."""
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
    require(manifest.get('engine') == 'nix' and isinstance(manifest.get('nix'), dict),
            'qualification requires a Nix build manifest')
    from nix_targets import qualification_evidence
    return qualification_evidence(tool, recipe, manifest_path, manifest, verify_file)


def qualification_scope(tool, recipe):
    workspace = tool.ROOT.parent.parent
    paths = [*scope(workspace, recipe), tool.ROOT/'tests', tool.ROOT/'simulation', tool.ROOT/'test.sh',
             tool.ROOT/'qualification.py', tool.ROOT/'qualification_checks.py', tool.ROOT/'qualification_physical.py',
             tool.ROOT/'flash_qualification.py', tool.ROOT/'flash_write_runner.py',
             tool.ROOT/'flash_write_transport.py', tool.ROOT/'applepie.py',
             tool.ROOT/'programming', tool.ROOT/'host_environment.py']
    if recipe.owner == 'raster-engine':
        project = workspace/'projects/raster-engine'
        paths.extend(project/name for name in ('scripts', 'experiments/amber-components', 'scenes', 'tests', 'shared', 'compiler', 'firmware', 'browser', 'http'))
    return paths


def identity(tool, recipe):
    return source_identity(tool.ROOT.parent.parent, qualification_scope(tool, recipe))


def semantic_qualification(tool, recipe):
    """Versioned test/physical contract inputs, not the execution environment.

    The implementation graph is verified separately against the retained manifest.
    Host provenance is still captured and compared across the live execution.
    Native suites intentionally share the reviewed examples library, while their
    test modules are selected by the registered check IDs.
    """
    from build_manifest import source_files, digest
    from qualification_checks import NATIVE
    root = tool.ROOT
    workspace = root.parent.parent
    paths = [*recipe.inputs, *recipe.qualification.fixtures,
             root/'qualification_checks.py', root/'qualification.py',
             root/'stage_contracts.py', (workspace/'toolchains/fpgatool')/'toolchain.lock.toml',
             workspace/'flake.lock']
    if recipe.entry is not None:
        paths.append(recipe.entry)
    if recipe.kind == 'board':
        # Keep the reviewed physical protocol and authorization semantics bound
        # to the record, but not the broker implementation or its client.
        paths += [root/'qualification_physical.py', root/'flash_qualification.py',
                  root/'flash_write_runner.py', root/'flash_write_transport.py',
                  root/'implementation.py', (workspace/'toolchains/fpgatool')/'toolchain/openxc7/acceptance.py']
    native = [name for name in recipe.qualification.checks if name in NATIVE]
    if native:
        paths += [root/'examples', workspace/'hardware/python', workspace/'hardware/boards/basys3/python', root/'test.sh', root/'scripts/run-tests.py',
                  root/'native_runtime.py', (workspace/'toolchains/fpgatool')/'toolchain/flake.nix',
                  (workspace/'toolchains/fpgatool')/'toolchain/flake.lock', (workspace/'toolchains/fpgatool')/'toolchain/patches']
        if recipe.owner != 'raster-engine':
            for name in native:
                for arg in NATIVE[name][1]:
                    if arg.startswith('test_'):
                        paths.append(root/'tests'/(arg.split('.')[0]+'.py'))
    if recipe.owner == 'raster-engine':
        project = workspace/'projects/raster-engine'
        paths += [project/'scripts', project/'scenes', project/'experiments/amber-components',
                  root/'programming/mini_filesystem.py', root/'programming/live_filesystem.py']
        paths += [project/'compiler', project/'shared', project/'firmware', project/'browser', project/'http', project/'tests/js']
        # Native tests explicitly import fixture modules from the test package.
        paths += [project/'tests/python']
    if 'parity-exact-rtl' in recipe.qualification.checks:
        paths += [root/'pypeline_parity.py', (workspace/'toolchains/fpgatool')/'toolchain/tests/pypeline-parity/check.vhd']
    if recipe.kind == 'simulation' or 'raster-runtime-exact-hdl' in recipe.qualification.checks:
        paths += [root/'simulation'/name for name in ('capture.py','driver.py','receiver.py','elaborate.py','vga.py')]
    files = source_files(workspace, paths)
    return {'schema': 1, 'files': files, 'sha256': digest(files)}


def current_qualification_graph(tool, recipe, published=None):
    """Evaluate semantic implementation and behavior identities, without realization."""
    from nix_targets import graph, behavior_graph, MACHINE_TARGETS, PARITY_OPENXC7
    workspace = tool.ROOT.parent.parent
    if recipe.kind == 'simulation':
        import subprocess
        return json.loads(subprocess.check_output(['nix', '--extra-experimental-features', 'nix-command flakes',
            '--offline', '--option', 'eval-cache', 'false', 'eval', '--read-only', '--json',
            '.#checks.x86_64-linux.uart-text-hdl-capture', '--apply',
            'p: { drv = p.drvPath; output = p.outPath; }'], cwd=workspace, text=True, timeout=120))
    if recipe.backend == 'fpgatool-vivado':
        from vivado_nix import graph as private_graph, semantic_source
        _, raw = discover(workspace)
        old = published['nix']['graph']
        return {'graph': private_graph(workspace, raw[recipe.id], {'sha256': old['privateInputSha256']}),
                'source': semantic_source(workspace, recipe)}
    system, rows = graph(workspace, recipe.id)
    result = {'system': system, 'graph': rows}
    if recipe.id in MACHINE_TARGETS | PARITY_OPENXC7:
        result['behavior_graph'] = behavior_graph(workspace, system, recipe.id)
    return result


def verify_current_graph(tool, recipe, published):
    current = current_qualification_graph(tool, recipe, published)
    nix = published['nix']
    if recipe.backend == 'fpgatool-vivado':
        require(current['graph'] == nix['graph'] and current['source'] == published.get('semantic_source'),
                'qualification private implementation inputs differ')
    else:
        require(all(nix.get(k) == v for k, v in current.items()), 'qualification implementation or behavior graph differs')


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
                capacity_owner_sha256=None, peak_bytes=None, requested=None, prepare_capacity=None):
    requested = recipe.id if requested is None else requested
    require(requested == recipe.id or requested in recipe.aliases, 'qualification requested target differs')
    directory = reserve_attempt(tool.BUILD_ROOT/'qualification', recipe.board, recipe.id)
    path = directory/'qualification.json'
    data = {'schema': 2, 'attempt_id': directory.name, 'target': recipe.id,
            'requested_target': requested, 'engine': 'nix', 'recipe_sha256': recipe_digest(recipe),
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
        semantic = semantic_qualification(tool, recipe)
        data['semantic_qualification'] = semantic
        if recipe.kind == 'simulation':
            data['simulation_graph'] = current_qualification_graph(tool, recipe)
        if recipe.kind == 'board':
            try:
                if existing is None:
                    capacity_check()
                    require(build, 'no build attempt supplied')
                    bit = targets.build_target(tool, Namespace(target=requested, board=recipe.board,
                                                                capacity_owner_sha256=capacity_owner_sha256, peak_bytes=peak_bytes))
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
        require(identity(tool, recipe) == before and semantic_qualification(tool, recipe) == semantic, 'qualification inputs changed during execution')
        if recipe.kind == 'simulation':
            require(data['simulation_graph'] == current_qualification_graph(tool, recipe), 'simulation graph changed during execution')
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
    require(data.get('engine') == 'nix', 'qualification requires Nix evidence')
    require(data.get('recipe_sha256') == recipe_digest(recipe), 'qualification recipe differs')
    if 'semantic_qualification' in data:
        require(data['semantic_qualification'] == semantic_qualification(tool, recipe), 'qualification semantic inputs differ')
    else:
        # Legacy compact records do not contain a semantic inventory. Never
        # silently reinterpret their old digest or modify historical evidence.
        require(data['source']['input_sha256'] == identity(tool, recipe)['input_sha256'], 'qualification inputs differ')
    checks = data['behavioral']['checks']
    require(set(checks) == set(recipe.qualification.checks) and all(row['status'] == 'passed' for row in checks.values()), 'incomplete behavioral checks')
    if recipe.kind == 'simulation':
        if 'semantic_qualification' in data:
            require(data.get('simulation_graph') == current_qualification_graph(tool, recipe), 'qualification simulation graph differs')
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
    require(published.get('engine') == 'nix' and isinstance(published.get('nix'), dict),
            'physical qualification requires a Nix build manifest')
    require(published.get('recipe_sha256') == recipe_digest(recipe) and
            published.get('recipe') == resolved_recipe(recipe, tool.ROOT.parent.parent) and
            published.get('options') == targets.effective_options(recipe, tool),
            'build recipe/options mismatch')
    require(data['build'].get('nix') == published['nix'] and
            data['build'].get('metrics') == published.get('implementation_acceptance') and
            isinstance(data['build'].get('metrics'), dict) and
            data['build'].get('source') == compact_source(published['source']),
            'checklist Nix evidence differs from published build')
    require(published.get('bitstream') == data['build']['artifact'] and
            published['bitstream'] in published.get('artifacts', []),
            'checklist artifact differs from published build bitstream')
    if 'semantic_qualification' in data:
        verify_current_graph(tool, recipe, published)
        for row in checks.values():
            verify_file(path.parent, row['log'])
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
    recipe = discover(tool.ROOT.parent.parent)[0].resolve(data['target'])
    data, bit = verify_qualification(tool, recipe, record)
    require(bit is not None, 'simulation has no physical checklist')
    require(not data['source']['dirty'] and not data['build']['source']['dirty'] and not identity(tool, recipe)['dirty'],
            'qualification requires clean recorded and current inputs')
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


def physical_summary(data, observed_at):
    """Durable qualification identity, independent of generated artifacts."""
    source = data['build']['source']
    graph = data['build']['nix']['graph']
    require(not source['dirty'] and not data['source']['dirty'], 'qualification summary requires committed inputs')
    from nix_execution import store_path
    if data['build']['nix'].get('execution_boundary') == 'private-external':
        from build_manifest import digest
        input_hash = digest(graph)
    else:
        drv = store_path(graph['pack']['drv'])
        require(drv.endswith('.drv'), 'invalid qualification derivation')
        input_hash = Path(drv).name.split('-', 1)[0]
    states = {'passed': True, 'failed': False, 'pending': None}
    return {
        'target': data['target'],
        'commit': source['commit'],
        'nix_input_hash': input_hash,
        'bitstream_sha256': data['build']['artifact']['sha256'],
        'date': observed_at[:10],
        'physical': {name: states[row['status']] for name, row in data['physical']['tests'].items()},
        'evidence': '\n\n'.join(f"{name}:\n{row['observation']}" for name, row in data['physical']['tests'].items() if row.get('observation')),
    }


def publish_physical_summary(data, workspace):
    """Publish a Git-reviewable checklist beside its canonical target module."""
    if not any(row['status'] in ('passed', 'failed') for row in data['physical']['tests'].values()):
        return
    from nix_targets import registration_path
    owner, name = data['target'].rsplit('/', 1)
    module = registration_path(workspace, owner, name)
    require(module.is_file() and module.resolve() == module, 'missing canonical target module')
    path = module.with_name('qualification.yaml')
    write_physical_summary(path, physical_summary(data, timestamp()))


def write_physical_summary(path, summary):
    summary = dict(summary)
    physical = summary.pop('physical')
    evidence = summary.pop('evidence')
    # JSON scalar syntax is valid YAML, including quoted dates and hashes.
    lines = [f'{key}: {json.dumps(value)}' for key, value in summary.items()]
    lines += ['', 'physical:']
    lines += [f'  {json.dumps(key)}: {json.dumps(value)}' for key, value in physical.items()]
    if evidence:
        lines += ['', 'evidence: |']
        lines += ['  ' + line if line.strip() else '' for line in evidence.splitlines()]
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write('\n'.join(lines) + '\n')
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def record_observation(tool, record, bitstream, test_id, verdict, observation):
    """Record actual supervised results; never access hardware."""
    with edit_record(record):
        recipe, data, bit = observation_context(tool, record)
        require(bitstream.is_file() and sha256(bitstream) == data['build']['artifact']['sha256'],
                'observed bitstream differs from qualified artifact')
        update_observation(data, test_id, verdict, observation)
        atomic_json(record, data)
        publish_physical_summary(data, tool.ROOT.parent.parent)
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
                publish_physical_summary(data, tool.ROOT.parent.parent)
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
                               quad=quad, authorization=authorization, journal=True)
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
            publish_physical_summary(data, tool.ROOT.parent.parent)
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
    with build_guard(tool.ROOT.parent.parent, getattr(args, 'capacity_owner_sha256', None)):
        return _matrix(tool, args)


def _matrix(tool, args):
    recipes = select(discover(tool.ROOT.parent.parent)[0], args.target, args.project, args.all_targets)
    owner = getattr(args, 'capacity_owner_sha256', None)
    capacity_guard(owner)
    def prepare_capacity():
        capacity_guard(owner)
        return owner
    rows = []
    for recipe in recipes:
        try:
            path, result = qualify_one(tool, recipe,
                                       existing=Path(args.build_manifest).expanduser().absolute() if args.build_manifest else None,
                                       capacity_check=lambda: capacity_guard(owner), capacity_owner_sha256=owner,
                                       peak_bytes=getattr(args, 'peak_bytes', None),
                                       requested=args.target, prepare_capacity=prepare_capacity)
            rows.append({'target': recipe.id, 'record': str(path), 'build': result['build']['status'],
                         'behavioral': result['behavioral']['status'], 'physical': result['physical']['status'], 'ok': software_passed(result)})
        except Exception as exc:
            rows.append({'target': recipe.id, 'ok': False, 'error': str(exc)})
    print(json.dumps({'targets': rows}, indent=2))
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
        if args.peak_bytes is not None and (args.build_manifest or not args.capacity_owner_sha256):
            parser.error('--peak-bytes requires a new Nix implementation build and an explicit capacity lease')
        if args.build_manifest and not args.target:
            parser.error('--build-manifest requires a single --target')
        if args.build_manifest and discover(tool.ROOT.parent.parent)[0].resolve(args.target).kind != 'board':
            parser.error('--build-manifest requires a board target')
        return matrix(tool, args)
    if command == 'qualify-physical':
        return load_and_check(tool, args.record.expanduser().absolute(), args.serial, args.uart_port,
                              authorize_flash_register=args.authorize_flash_register,
                              flash_preflight=args.flash_preflight, authorize_flash_write=args.authorize_flash_write)
    return record_observation(tool, args.record.expanduser().absolute(), args.bitstream.expanduser().absolute(),
                              args.test, args.verdict, args.observation)
