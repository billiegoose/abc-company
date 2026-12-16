"""Private execution of evaluated Nix Vivado targets; no vendor store outputs."""
import json
from pathlib import Path
import shutil
import subprocess

from build_manifest import digest, file_identity, sha256
from vivado_backend import (PROFILE, GENERIC, PHASES, VivadoContainer,
                            check_profile, implementation_evidence, podman_storage, stage_rtl)
from vivado_identity import RECEIPT, build_identity, verified_session, verify, script_identity

STAGES = ('elaborate', 'map', 'route', 'accept', 'pack')
TARGETS = frozenset(('examples/blink-vivado', 'tests/regression-suite/pypeline-parity-registers-vivado',
                     'tests/regression-suite/pypeline-parity-auto-vivado'))


def write(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False)+'\n')


def read(path):
    if not path.is_file() or path.is_symlink() or path.resolve() != path.absolute():
        raise ValueError(f'unsafe or missing Vivado artifact: {path}')
    return json.loads(path.read_text())


def identity(root, names):
    rows = []
    for name in names:
        path = root/name
        if not path.is_file() or path.is_symlink() or path.resolve() != path.absolute():
            raise ValueError(f'unsafe or missing Vivado artifact: {name}')
        rows.append(file_identity(path, root))
    return rows


def receipt_path():
    # Explicit alternate enrollment; never auto-enroll or overwrite a receipt.
    import os
    return Path(os.environ.get('FPGATOOL_VIVADO_RECEIPT', str(RECEIPT))).expanduser().absolute()


def graph(workspace, recipe, receipt):
    from nix_execution import store_path
    raw = json.loads(subprocess.check_output([
        'nix', '--extra-experimental-features', 'nix-command flakes', '--offline',
        '--option', 'eval-cache', 'false', 'eval', '--read-only', '--no-update-lock-file',
        '--json', '.#lib.evalVivadoGraph', '--apply',
        'f: f { recipe = builtins.fromJSON '+json.dumps(json.dumps(recipe, separators=(',', ':')))+'; privateInputSha256 = '+json.dumps(receipt['sha256'])+'; }'
    ], cwd=workspace, text=True, timeout=120))
    env = json.loads(subprocess.check_output([
        'nix', '--extra-experimental-features', 'nix-command flakes', '--offline',
        '--option', 'eval-cache', 'false', 'eval', '--read-only', '--no-update-lock-file',
        '--json', '.#packages.x86_64-linux.pipelinec-vivado-environment', '--apply',
        'p: { drv = p.drvPath; output = p.outPath; }'
    ], cwd=workspace, text=True, timeout=120))
    if set(env) != {'drv','output'} or not store_path(env['drv']).endswith('.drv') or store_path(env['output']).endswith('.drv'):
        raise ValueError('invalid Vivado Nix environment identity')
    if raw['recipeSha256'] != digest(recipe) or raw['privateInputSha256'] != receipt['sha256'] or set(raw['stages']) != set(STAGES):
        raise ValueError('invalid evaluated Vivado graph')
    expected_seconds = None
    if raw['batchSeconds'] != expected_seconds or ('identity' in receipt and receipt['identity']['execution']['batch_seconds'] != expected_seconds):
        raise ValueError('private receipt does not match evaluated batch duration')
    return dict(raw, environment=env)


def stage_record(root, plan, stage, inputs, names):
    path = root/'nix'/stage
    path.mkdir(parents=True)
    receipt = {'schema':1,'stage':stage,'backend':'vivado','device':'xc7a35tcpg236-1',
               'system':plan['system'],'graphSha256':digest(plan),'inputs':inputs}
    write(path/'input-receipt.json', receipt)
    write(path/'stage-manifest.json', dict(receipt,status='succeeded',artifacts=identity(root,names)))
    return sha256(path/'stage-manifest.json')


def replay_stage(root, plan, stage, inputs, names, *, expected=None):
    path = root/'nix'/stage
    receipt = {'schema':1,'stage':stage,'backend':'vivado','device':'xc7a35tcpg236-1',
               'system':plan['system'],'graphSha256':digest(plan),'inputs':inputs}
    if read(path/'input-receipt.json') != receipt or read(path/'stage-manifest.json') != dict(receipt,status='succeeded',artifacts=identity(root,names)):
        raise ValueError(f'Vivado {stage} receipt or artifact identity differs')
    actual = sha256(path/'stage-manifest.json')
    if expected is not None and actual != expected:
        raise ValueError(f'Vivado {stage} predecessor identity differs')
    return actual


def rtl_names(tool, root):
    from pypeline_parity import rtl_inputs
    files = rtl_inputs(root, lambda p:(root/p).read_text())
    rows = identity(root,files)
    clocks = (root/'pipelinec/clocks.xdc').read_text().splitlines()
    if clocks != ['create_clock -add -name clk_100p0 -period 10.0 -waveform {0 5.0} [get_ports {clk_100p0}]']:
        raise ValueError('unexpected Vivado RTL clock constraints')
    for name in ('blink.xdc','implement.tcl','bitstream.tcl'):
        if sha256(root/'vivado-inputs'/name) != sha256(PROFILE/name):
            raise ValueError('staged Vivado script differs from reviewed source')
    split = files.index(Path('pipelinec/top/top.vhd'))
    ordered = files[:split]+list(reversed(files[split:]))
    staged = identity(root,[Path('vivado-inputs')/f'hdl-{i:04d}.vhd' for i in range(len(ordered))])
    if set(p.name for p in (root/'vivado-inputs').glob('hdl-*.vhd')) != {Path(r['path']).name for r in staged}:
        raise ValueError('unexpected staged Vivado RTL')
    if [r['sha256'] for r in staged] != [r['sha256'] for r in identity(root,ordered)]:
        raise ValueError('staged RTL differs from ordered compiler closure')
    return {'compilerOrder':rows,'vivadoOrder':staged}


def elaboration_files(root, recipe):
    names = ['elaborate.log','pipelinec/vhdl_files.txt','pipelinec/clocks.xdc','rtl-files.json','compiler-identity.json',
             'vivado-inputs/blink.xdc','vivado-inputs/implement.tcl','vivado-inputs/bitstream.tcl']
    rtl = read(root/'rtl-files.json')
    names += [r['path'] for group in rtl.values() for r in group]
    if recipe.implementation.verify:
        names.append('verify-rtl.log')
        if recipe.implementation.verify == 'parity-auto':
            from pypeline_parity import sweep_evidence
            def get(p):
                if str(p) not in names: names.append(str(p))
                return (root/p).read_text()
            sweep_evidence(root,'vivado',get)
    return names


MAP_FILES = ['synth.dcp','map/version.txt','map/phases.tsv','map/clocks.rpt','map/implement.log','map/implement.jou','map-podman.log']
ROUTE_FILES = ['opt.dcp','placed.dcp','routed.dcp','route/version.txt','route/phases.tsv','route/implement.log','route/implement.jou','route-podman.log','drc.tsv',
               'timing.tsv','pins.rpt','route.rpt','utilization.rpt','timing.rpt','coverage.rpt','drc.rpt']


PACK_FILES = ['output.bit','bitstream.log','bitstream.jou','bitstream-podman.log']


def execution_names(root, stage):
    """Derive local input names from the ordered upstream closure, not a glob."""
    if stage == 'map':
        rtl = read(root/'rtl-files.json')['vivadoOrder']
        return [f'hdl-{i:04d}.vhd' for i in range(len(rtl))] + ['blink.xdc', 'implement.tcl']
    if stage == 'route':
        return ['implement.tcl']
    if stage == 'pack':
        return ['bitstream.tcl']
    raise ValueError(f'unsupported Vivado execution stage: {stage}')


def execution_inputs(root, stage):
    """Require exact local copies of the upstream RTL/scripts on every replay."""
    names = execution_names(root, stage)
    local = identity(root, [f'{stage}/{name}' for name in names])
    upstream = identity(root, [f'vivado-inputs/{name}' for name in names])
    if [(r['sha256'], r['bytes']) for r in local] != [(r['sha256'], r['bytes']) for r in upstream]:
        raise ValueError(f'Vivado {stage} execution input differs from upstream')
    # Tcl reads a glob, so an extra matching entry (even a symlink or directory)
    # must not change the actual synthesis closure. Later stages read no HDL.
    expected = {name for name in names if name.startswith('hdl-')}
    actual = {p.name for p in (root/stage).glob('hdl-*.vhd')}
    if actual != expected:
        raise ValueError(f'unexpected Vivado {stage} RTL inputs')
    return local


def stage_inputs(root, stage, **dependencies):
    return dict(dependencies, executionInputs=execution_inputs(root, stage))


def stage_files(root, stage):
    reports = {'map': MAP_FILES, 'route': ROUTE_FILES, 'pack': PACK_FILES}[stage]
    return reports + [f'{stage}/{name}' for name in execution_names(root, stage)]


def prepare_execution_inputs(root, stage):
    names = execution_names(root, stage)
    work = root/stage
    work.mkdir()
    identity(root, [f'vivado-inputs/{name}' for name in names])
    for name in names:
        shutil.copyfile(root/'vivado-inputs'/name, work/name)
    execution_inputs(root, stage)
    return work


def check_execution_inputs(root, stage, before):
    if execution_inputs(root, stage) != before['executionInputs']:
        raise ValueError(f'Vivado {stage} execution inputs changed during execution')


def acceptance(tool, root, recipe):
    from vivado_backend import phase_records
    # Combined native phase parser retains its strict order, including both checkpoints.
    phases = phase_records((root/'map/phases.tsv').read_text()+(root/'route/phases.tsv').read_text())
    if [p['name'] for p in phases if p['status']=='passed'] != list(PHASES):
        raise ValueError('incomplete Vivado implementation phases')
    if any(not (root/name).stat().st_size for name in MAP_FILES+ROUTE_FILES if name!='drc.tsv'):
        raise ValueError('empty implementation evidence')
    for stage in ('map','route'):
        if not (root/stage/'version.txt').read_text().startswith('Vivado v2024.2 '):
            raise ValueError('incorrect Vivado version')
    evidence = implementation_evidence(root,tool.ROOT.parent.parent/tool.board_config(recipe.board)['backend']['constraints'])
    rows = [line.split('\t') for line in (root/'drc.tsv').read_text().splitlines()]
    if any(len(r)!=2 or r[0] not in ('Warning','Advisory','Info') or not r[1] for r in rows):
        raise ValueError('blocking or invalid Vivado DRC evidence')
    evidence['drc'] = rows
    if recipe.implementation.verify:
        from qualification import parity_evidence
        inv = {r['path']:r for r in identity(root,elaboration_files(root,recipe))}
        _, timing = parity_evidence(root,'vivado',recipe.implementation.verify,inv)
        evidence['compiler_timing'] = timing
    return evidence


def environment_receipt(root, plan, *, context=None):
    """Validate retained closure evidence, and bind live consumption to its admission."""
    from nix_execution import store_path
    record = read(root/'nix/environment-attempt.json')
    # Historical replay has no active guest or lease. Only live consumption
    # supplies the independently established execution context.
    if context is not None and {key: record.get(key) for key in
            ('workspace', 'lease_sha256', 'guest_mount')} != context:
        raise ValueError('Vivado public Nix environment execution context differs')
    closure = read(root/'nix/environment-closure.json')
    env = plan['environment']
    if (record['status'] != 'passed' or record['cleanup'] != 'verified-absent' or
            record['derivation'] != env['drv'] or record['outputs'] != [env['output']] or
            record['closure_sha256'] != sha256(root/'nix/environment-closure.json') or
            set(record['closure_paths']) != set(closure)):
        raise ValueError('Vivado public Nix environment realization differs')
    for path, info in closure.items():
        store_path(path)
        if not info['narHash'] or info['narSize'] <= 0 or not set(info['references']) <= set(closure):
            raise ValueError('invalid environment closure identity')
    if env['drv'] not in closure or closure[env['output']]['deriver'] != env['drv']:
        raise ValueError('environment output is not from evaluated derivation')
    return digest(closure)


def native(tool, root, guest, plan, attempt, stage, *args):
    from bounded_podman import BoundedWorkspace
    name = 'abc-vivado-'+root.name+'-'+stage
    work = tool.container_design_path(root)
    scratch = BoundedWorkspace(root,name)
    env = plan['environment']['output']
    # Resolve PATH inside the read-only public Nix closure. Keep the vendor
    # wrapper first when the elaborator selects Vivado characterization.
    argv = guest.container_prefix(name,'-v',f'{tool.NIX_VOLUME}:/nix:ro',
                                  '-v',f'{tool.ROOT}:/workspace:ro','-v',f'{tool.ROOT.parent.parent}/hardware:/hardware:ro','-v',f'{tool.ROOT.parent.parent}/projects/anana-i:/anana-i:ro',*scratch.mounts(work),workdir=work)
    argv += ['sh','-ec','env=$1; shift; export PATH="$(cat "$env/tool-path"):/usr/bin:/bin"; '
             'export PYTHONPATH=/hardware/python:/hardware/boards/basys3/python:/anana-i; export FPGA_TOOL_PIPELINEC_PYTHON="$env/python/bin/python3" FPGA_STAGE_PREPATCHED=1 PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1; '
             'exec "$@"','pinned-environment',env,*args]
    log = root/(stage+'.log')
    attempt.stage(stage,lambda:guest.run_bounded(argv,log,scratch,name).check_returncode(),argv=argv,log=log)


def verify_compiler(workspace, root):
    compiler = read(root/'compiler-identity.json')
    lock = json.loads((workspace/'flake.lock').read_text())['nodes']['pipelinec']['locked']
    names = ['pypeline-native-clock-wires.patch','pypeline-boolop-instance-names.patch',
             'pipelinec-timing-snapshot-memory.patch','pipelinec-vivado-local-threads.patch']
    if (compiler['schema'] != 1 or compiler['profile'] != 'vivado' or compiler['rev'] != lock['rev'] or
            compiler['narHash'] != lock['narHash'] or compiler['patches'] != [
                {'name':n,'sha256':sha256(workspace/'toolchains/fpgatool/toolchain/patches'/n)} for n in names]):
        raise ValueError('Vivado compiler identity differs from pinned root flake')
    return compiler


def semantic_source(workspace, recipe):
    """Private stages have no Nix derivation to identify their actual source.

    Record declared design bytes and the scripts actually consumed by the
    private compiler and implementation, not the host capacity executor.
    """
    from build_manifest import source_files
    tool = workspace/'platform/fpgatool'
    paths = [*recipe.inputs, (workspace/'toolchains/fpgatool')/'toolchain/openxc7/elaborate.sh',
             (workspace/'toolchains/fpgatool')/'toolchain/vivado/implement.tcl', (workspace/'toolchains/fpgatool')/'toolchain/vivado/bitstream.tcl',
             (workspace/'toolchains/fpgatool')/'toolchain/vivado/blink.xdc', (workspace/'toolchains/fpgatool')/'toolchain/vivado/bin/vivado',
             (workspace/'toolchains/fpgatool')/'toolchain/vivado/Containerfile', workspace/'hardware/boards/basys3/pins.xdc',
             tool/'vivado_backend.py', tool/'vivado_nix.py', tool/'implementation.py', tool/'stage_contracts.py',
             (workspace/'toolchains/fpgatool')/'toolchain/openxc7/acceptance.py']
    if recipe.implementation.verify:
        paths += [tool/'pypeline_parity.py', (workspace/'toolchains/fpgatool')/'toolchain/tests/pypeline-parity/check.vhd']
    files = source_files(workspace, paths)
    return {'files':files, 'input_sha256':digest(files)}


def elaborate_inputs(root, plan, source):
    return {'privateInputSha256':plan['privateInputSha256'],'sourceSha256':source['input_sha256'],
            'environmentClosureSha256':environment_receipt(root,plan),
            'privateReceiptSha256':sha256(root/'nix/private-input.json'),
            'options':plan['elaboration']}


def verify_pipeline(tool, root, recipe, plan, source):
    from implementation import check_recipe_device
    if read(root/'rtl-files.json') != rtl_names(tool,root):
        raise ValueError('ordered RTL manifest differs')
    verify_compiler(tool.ROOT.parent.parent,root)
    elab = replay_stage(root,plan,'elaborate',elaborate_inputs(root,plan,source),elaboration_files(root,recipe))
    mapped = replay_stage(root,plan,'map',stage_inputs(root,'map',elaborate=elab),stage_files(root,'map'))
    routed = replay_stage(root,plan,'route',stage_inputs(root,'route',map=mapped,checkpointSha256=sha256(root/'synth.dcp')),stage_files(root,'route'))
    metrics = acceptance(tool,root,recipe)
    if read(root/'acceptance.json') != metrics:
        raise ValueError('Vivado acceptance metrics differ')
    accepted = replay_stage(root,plan,'accept',{'elaborate':elab,'map':mapped,'route':routed},['acceptance.json'])
    bit = root/'output.bit'
    replay_stage(root,plan,'pack',stage_inputs(root,'pack',route=routed,accept=accepted,checkpointSha256=sha256(root/'routed.dcp')),stage_files(root,'pack'))
    check_recipe_device(bit,'xc7a35tcpg236-1',recipe)
    return metrics,bit


def execute(tool, root, recipe, attempt, plan, admission, receipt_file, receipt):
    from nix_execution import run_build, provisioned_store
    from bounded_podman import machine
    from implementation import check_recipe_device
    workspace = tool.ROOT.parent.parent
    reservation = admission.reservation
    class GuardedReservation:
        def check_scratch(self, path, required):
            reservation.check_scratch(path, required)
            admission.check(required)
        def __getattr__(self, name):
            return getattr(reservation, name)
    guarded = GuardedReservation()
    env = plan['environment']
    from nix_developer import prepare_transfer
    transfer = {'prepare': prepare_transfer, 'live_logs': True}
    execution = attempt.stage('nix-realize',lambda:run_build(workspace,reservation.owner_sha256,env['drv'],admission.peak,admission=admission,**transfer))
    with reservation.lock_scratch():
        admission.check()
        (root/'nix').mkdir()
        shutil.copyfile(execution/'attempt.json',root/'nix/environment-attempt.json')
        shutil.copyfile(execution/'closure.log',root/'nix/environment-closure.json')
        _,mount = provisioned_store()
        environment_receipt(root,plan,context={'workspace':str(workspace.resolve()),
                                               'lease_sha256':reservation.owner_sha256,
                                               'guest_mount':mount})
        envpath = mount+'/store/'+Path(env['output']).name
        from nix_execution import store_path
        compiler_store = store_path(machine('readlink',envpath+'/compiler',capture_output=True).stdout.strip())
        closure = read(root/'nix/environment-closure.json')
        if compiler_store not in closure[env['output']]['references'] or compiler_store not in closure:
            raise ValueError('prepared compiler is not in the realized environment closure')
        compiler_path = mount+'/store/'+Path(compiler_store).name+'/compiler-identity.json'
        (root/'compiler-identity.json').write_text(machine('cat',compiler_path,capture_output=True).stdout)
        compiler = verify_compiler(workspace,root)
        attempt.data['toolchain']['pipelinec_revision'] = compiler['rev']
        attempt.data['toolchain']['nix_compiler_identity'] = compiler
        # Preserve the actual receipt, not any proprietary installation bytes.
        write(root/'nix/private-input.json',receipt)
        (root/'nix/private-input.json').chmod(0o600)
        guest = VivadoContainer(guarded,root,podman_storage(),bounded=True,batch_seconds=plan['batchSeconds'])
        with verified_session(guest,receipt_file) as verified:
            if verified != receipt: raise ValueError('private input changed after graph evaluation')
            attempt.data['toolchain']['vivado_private_input'] = verified['sha256']
            attempt.data['toolchain']['vivado_podman_image'] = guest.image
            attempt.data['toolchain']['vivado_build_identity'] = build_identity(verified,guest,verified['identity']['scripts'])
            attempt.write()
            container = tool.container_design_path
            args = ['bash',container(GENERIC/'elaborate.sh'),env['output']+'/compiler',container(recipe.entry),container(root),
                    container(PROFILE/'blink.xdc'),'xc7a35tcpg236-1','xc7a35tcpg236.bin','--vivado']
            if recipe.implementation.synthesis == 'explicit-registers': args.append('--comb')
            native(tool,root,guest,plan,attempt,'elaborate',*args)
            admission.check()
            attempt.stage('stage-rtl',lambda:stage_rtl(root,container(root/'pipelinec'),guarded,native=True))
            if recipe.implementation.verify:
                native(tool,root,guest,plan,attempt,'verify-rtl',env['output']+'/python/bin/python3',
                       container(tool.ROOT/'pypeline_parity.py'),container(root),recipe.implementation.verify,'vivado')
            write(root/'rtl-files.json',rtl_names(tool,root))
            source=attempt.data.get('semantic_source',attempt.data['source'])
            elab=stage_record(root,plan,'elaborate',elaborate_inputs(root,plan,source),elaboration_files(root,recipe))
            admission.check()
            def replay_elaboration():
                if read(root/'rtl-files.json') != rtl_names(tool,root):
                    raise ValueError('ordered RTL manifest differs')
                replay_stage(root,plan,'elaborate',elaborate_inputs(root,plan,source),elaboration_files(root,recipe),expected=elab)
            def map_stage():
                replay_elaboration()
                work=prepare_execution_inputs(root,'map')
                inputs=stage_inputs(root,'map',elaborate=elab)
                guest.batch('implement',stage='map',workdir=work).check_returncode()
                check_execution_inputs(root,'map',inputs)
                (work/'synth.dcp').rename(root/'synth.dcp')
                return stage_record(root,plan,'map',inputs,stage_files(root,'map'))
            mapped=attempt.stage('map',map_stage)
            admission.check()
            def route_stage():
                replay_elaboration()
                replay_stage(root,plan,'map',stage_inputs(root,'map',elaborate=elab),stage_files(root,'map'),expected=mapped)
                checkpoint=sha256(root/'synth.dcp')
                work=prepare_execution_inputs(root,'route')
                inputs=stage_inputs(root,'route',map=mapped,checkpointSha256=checkpoint)
                guest.batch('implement',stage='route',workdir=work,checkpoint=root/'synth.dcp').check_returncode()
                check_execution_inputs(root,'route',inputs)
                if sha256(root/'synth.dcp')!=checkpoint: raise ValueError('synthesis checkpoint changed')
                for name in ROUTE_FILES:
                    if '/' not in name and name!='route-podman.log': (work/name).rename(root/name)
                return stage_record(root,plan,'route',inputs,stage_files(root,'route'))
            routed=attempt.stage('route',route_stage)
            admission.check()
            def accept_stage():
                replay_elaboration()
                replay_stage(root,plan,'map',stage_inputs(root,'map',elaborate=elab),stage_files(root,'map'),expected=mapped)
                replay_stage(root,plan,'route',stage_inputs(root,'route',map=mapped,checkpointSha256=sha256(root/'synth.dcp')),stage_files(root,'route'),expected=routed)
                metrics=acceptance(tool,root,recipe)
                # Acceptance report is an ordinary host artifact, not a store output.
                write(root/'acceptance.json',metrics)
                return metrics,stage_record(root,plan,'accept',{'elaborate':elab,'map':mapped,'route':routed},['acceptance.json'])
            metrics,accepted=attempt.stage('acceptance',accept_stage)
            attempt.data['implementation_acceptance']=metrics
            def pack_stage():
                replay_elaboration()
                replay_stage(root,plan,'map',stage_inputs(root,'map',elaborate=elab),stage_files(root,'map'),expected=mapped)
                replay_stage(root,plan,'accept',{'elaborate':elab,'map':mapped,'route':routed},['acceptance.json'],expected=accepted)
                checkpoint=sha256(root/'routed.dcp')
                replay_stage(root,plan,'route',stage_inputs(root,'route',map=mapped,checkpointSha256=sha256(root/'synth.dcp')),stage_files(root,'route'),expected=routed)
                work=prepare_execution_inputs(root,'pack')
                inputs=stage_inputs(root,'pack',route=routed,accept=accepted,checkpointSha256=checkpoint)
                guest.batch('bitstream',workdir=work).check_returncode()
                check_execution_inputs(root,'pack',inputs)
                if sha256(root/'routed.dcp')!=checkpoint: raise ValueError('accepted checkpoint changed')
                for name in ('output.bit','bitstream.log','bitstream.jou'): (work/name).rename(root/name)
                check_recipe_device(root/'output.bit','xc7a35tcpg236-1',recipe)
                stage_record(root,plan,'pack',inputs,stage_files(root,'pack'))
            attempt.stage('pack',pack_stage)
        admission.check()
        return verify_pipeline(tool,root,recipe,plan,attempt.data.get('semantic_source',attempt.data['source']))


def build(tool, args, recipe, raw):
    from build_manifest import Attempt, reserve_attempt, source_files, source_identity
    from nix_targets import scope, retained_check, allocation_bound
    from nix_execution import Admission
    from targets import effective_options
    workspace=tool.ROOT.parent.parent
    root=reserve_attempt(tool.BUILD_ROOT,recipe.board,recipe.id)
    attempt=Attempt(root,workspace,recipe,args.target,effective_options(recipe,tool))
    attempt.data['engine']='nix'
    paths=scope(workspace,recipe)+[tool.ROOT/'vivado_identity.py',Path(__file__).resolve(),tool.ROOT/'bounded_podman.py',tool.ROOT/'pypeline_parity.py']
    try:
        before=attempt.stage('source-identity',lambda:source_identity(workspace,paths))
        attempt.data['source']=before
        semantic = semantic_source(workspace,recipe)
        attempt.data['semantic_source']=semantic
        attempt.data['toolchain']['pins']=tool.lock_config()
        attempt.data['qualification']['fixtures']=source_files(workspace,recipe.qualification.fixtures)
        receipt_file=receipt_path()
        def evaluate():
            if before['dirty']: raise ValueError('Nix named builds require a clean tracked worktree')
            if not receipt_file.is_file() or receipt_file.is_symlink() or receipt_file.stat().st_mode & 0o077:
                raise ValueError('missing or non-private Vivado receipt')
            receipt=read(receipt_file)
            verify(receipt,receipt)
            # Check local script identities even before public environment realization.
            from vivado_identity import SCRIPTS, check_scripts
            check_scripts(receipt, [script_identity(name) for name in SCRIPTS])
            check_profile(recipe,attempt.data['options']['device']['part'])
            from build_guard import current_guard
            from nix_execution import active_admission
            admission=(active_admission(workspace) if current_guard() is not None else
                       Admission(workspace,getattr(args,'capacity_owner_sha256',None),getattr(args,'peak_bytes',None)))
            admission.begin()
            from nix_developer import start_machine, evaluate as materialize
            import nix_execution as nx
            directory = root/'environment-evaluation'
            directory.mkdir()
            with admission.reservation.lock_scratch():
                start_machine(admission, directory)
                nx.verify_machine_connection()
                if nx.podman_json('ps', '--format', 'json'):
                    raise ValueError('running containers prevent exclusive build execution')
                _, drv = materialize(workspace, '.#packages.x86_64-linux.pipelinec-vivado-environment', directory, admission)
                plan = graph(workspace,raw,receipt)
                if plan['environment']['drv'] != drv:
                    raise ValueError('materialized Vivado environment differs from graph')
            return receipt,plan,admission
        receipt,plan,admission=attempt.stage('nix-evaluate',evaluate)
        attempt.data['nix']={'system':plan['system'],'graph':plan,'projection':raw,'projection_sha256':digest(raw),'execution_boundary':'private-external'}
        attempt.write()
        metrics,bit=execute(tool,root,recipe,attempt,plan,admission,receipt_file,receipt)
        result=root/(recipe.implementation.bitstream+'.bit')
        def publish():
            if source_identity(workspace,paths)!=before or semantic_source(workspace,recipe)!=semantic or graph(workspace,raw,receipt)!=plan or read(receipt_file)!=receipt:
                raise ValueError('source, graph or private receipt changed during build')
            retained_check(admission,root,allocation_bound(bit.stat().st_size))
            try:
                shutil.copyfile(bit,result)
                retained_check(admission,root)
                return file_identity(result,root)
            except BaseException:
                result.unlink(missing_ok=True)
                raise
        with admission.reservation.lock_scratch():
            attempt.data['bitstream']=attempt.stage('verify-result',publish)
    except BaseException as exc:
        attempt.finish(exc)
        if isinstance(exc,(KeyboardInterrupt,SystemExit)): raise
        raise tool.FPGAToolError(f'{exc}; see {attempt.path}') from exc
    attempt.finish()
    from storage_reclaim import completion
    from build_guard import current_guard
    if current_guard() is None:
        completion(workspace, admission.reservation.owner_sha256, root)
    print(f'Built {result}',flush=True)
    return result


def qualification_evidence(tool,recipe,manifest_path,manifest,verify_file):
    from build_manifest import source_identity
    from nix_targets import scope,discover
    workspace=tool.ROOT.parent.parent
    root=manifest_path.parent
    source=manifest['source']; nix=manifest['nix']; plan=nix['graph']
    paths=scope(workspace,recipe)+[tool.ROOT/'vivado_identity.py',Path(__file__).resolve(),tool.ROOT/'bounded_podman.py',tool.ROOT/'pypeline_parity.py']
    recorded=manifest.get('semantic_source')
    current=semantic_source(workspace,recipe) if recorded is not None else source_identity(workspace,paths)
    _,raw=discover(workspace)
    receipt=read(root/'nix/private-input.json')
    verify(receipt,receipt)
    from vivado_identity import SCRIPTS, check_scripts
    check_scripts(receipt, [script_identity(name) for name in SCRIPTS])
    if (recipe.id not in TARGETS or (recorded if recorded is not None else source)['files']!=current['files'] or (recorded if recorded is not None else source)['input_sha256']!=current['input_sha256']
            or source['input_sha256']!=digest(source['files']) or nix['projection']!=raw[recipe.id]
            or nix['projection_sha256']!=digest(raw[recipe.id]) or graph(workspace,raw[recipe.id],receipt)!=plan
            or nix['system']!=plan['system'] or nix['execution_boundary']!='private-external'
            or manifest['toolchain']['pins']!=tool.lock_config()):
        raise ValueError('Vivado Nix build inputs differ')
    expected=['source-identity','nix-evaluate','nix-realize','elaborate','stage-rtl']
    if recipe.implementation.verify: expected.append('verify-rtl')
    expected+=['map','route','acceptance','pack','verify-result']
    if [s['name'] for s in manifest['stages']]!=expected or any(s['status']!='passed' for s in manifest['stages']):
        raise ValueError('incomplete private Vivado stages')
    inventory={r['path']:r for r in manifest['artifacts']}
    if len(inventory)!=len(manifest['artifacts']): raise ValueError('duplicate artifacts')
    for row in inventory.values(): verify_file(root,row)
    names=set(elaboration_files(root,recipe)+stage_files(root,'map')+stage_files(root,'route')+stage_files(root,'pack')+['acceptance.json','nix/private-input.json','nix/environment-attempt.json','nix/environment-closure.json'])
    names.update(f'nix/{stage}/{name}' for stage in STAGES for name in ('stage-manifest.json','input-receipt.json'))
    if not names <= inventory.keys(): raise ValueError('incomplete private artifact inventory')
    metrics,exported=verify_pipeline(tool,root,recipe,plan,recorded if recorded is not None else source)
    bit=verify_file(root,manifest['bitstream'])
    compiler=verify_compiler(workspace,root)
    tc=manifest['toolchain']
    if (metrics!=manifest['implementation_acceptance'] or bit.name!=recipe.implementation.bitstream+'.bit'
            or manifest['bitstream']!=inventory.get(bit.name) or sha256(bit)!=sha256(exported)
            or tc['nix_compiler_identity']!=compiler or tc['pipelinec_revision']!=compiler['rev']
            or tc['vivado_private_input']!=receipt['sha256']
            or tc['vivado_podman_image'].removeprefix('sha256:')!=receipt['identity']['runtime']['id']
            or tc['vivado_build_identity']!=digest({'private_input':receipt['sha256'],'execution':receipt['identity']['execution'],'scripts':receipt['identity']['scripts']})):
        raise ValueError('Vivado published evidence differs')
    return bit,{'manifest':file_identity(manifest_path,root),'attempt_id':root.name,
                'source':{k:source[k] for k in ('commit','dirty','input_sha256')},'artifact':manifest['bitstream'],
                'metrics':metrics,'implementation_reports':[inventory[n] for n in sorted(names)],'toolchain':tc,'options':manifest['options'],'nix':nix}
