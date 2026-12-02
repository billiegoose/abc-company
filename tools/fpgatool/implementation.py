"""Shared host-side implementation orchestration for named FPGA targets.

The raster-engine profile retains the physically qualified split OpenXC7
flow. Its mapping and acceptance checks are design-specific, not global
settings for arbitrary FPGA designs.
"""
from pathlib import Path
import json
import shutil
import sys

PROFILE = Path(__file__).resolve().parent / 'toolchain/raster-engine'
GENERIC = PROFILE.parent / 'openxc7'
# The acceptance module lives with its toolchain inputs, which are already
# covered by the attempt source manifest.
sys.path.insert(0, str(GENERIC))
import acceptance


def nix_prefix(tool, compiler, *, corrected=False):
    prefix = tool.podman_base(pipelinec_dir=compiler)
    if corrected:
        prefix[-1:-1] = ['--env', 'FPGA_TOOL_CHIPDB_DIR=/workspace/build/font-v2-timingdb']
    return prefix + ['nix', '--extra-experimental-features', 'nix-command flakes',
                     'develop', 'path:/workspace/toolchain', '--command']


def record_acceptance(attempt, evidence):
    attempt.data['implementation_acceptance'] = evidence
    attempt.write()


def raster_route_acceptance(build, required):
    import importlib.util
    spec = importlib.util.spec_from_file_location('raster_check_timing', PROFILE/'check_timing.py')
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    top = build/'pipelinec/top'
    report = acceptance.read_json(top/'fixed-60-timing.json')
    log = (top/'fixed-60-route.log').read_text()
    matched = checker.check_timing(report, log, required)
    evidence = acceptance.check_route(report, log, acceptance.read_json(top/'fixed-60-routed.json'))
    evidence['matched_clocks'] = matched
    evidence['timing_model'] = 'rfv2-corrected'
    mapped = acceptance.top_module(acceptance.read_json(top/'fixed-route-input.json'))
    evidence['sequential_clock_coverage'] = acceptance.check_sequential_coverage(mapped, report, log, raster=True)
    evidence['mapped_device_resources'] = acceptance.check_basys3_resources(mapped)
    audit = acceptance.read_json(top/'fixed-pin-audit.json')
    if audit['resources']['dsp'] != 0:
        raise acceptance.TimingError('RFV2 timing model does not qualify DSP usage')
    return evidence


def run_raster_openxc7(tool, build, entry, seed, bitstream, *, buffer_bram_inputs=False, required_clocks=None, attempt=None):
    if buffer_bram_inputs:
        (build/'buffer-bram-inputs.json').write_text('{}\n')
    def phase(name, action):
        return attempt.stage(name, action) if attempt is not None else action()

    def command(name, argv, log):
        if attempt is not None:
            return attempt.command(tool, name, argv, log_path=log)
        return tool.run(argv, log_path=log)

    phase('podman', tool.ensure_podman)
    phase('nix-volume', tool.ensure_nix_volume)
    compiler = phase('compiler-checkout', tool.ensure_pipelinec)
    if attempt is not None:
        record_compiler(attempt, compiler)
    timing = tool.BUILD_ROOT/'font-v2-timingdb'
    for name in ('elaborate.sh', 'map.sh', 'route.sh', 'pack.sh', 'prepare_mapping.py', 'check_timing.py'):
        shutil.copy2(PROFILE/name, build/name)
    prefix = nix_prefix(tool, compiler, corrected=True)
    container = tool.container_design_path
    if not all((timing/name).is_file() for name in ('xc7a35tcpg236.bin','timing-audit.json')):
        if timing.exists():
            raise ValueError(f'Timing database is incomplete: {timing}')
        command('timing-database', prefix+['python3', 'scripts/build_font_v2_timing_db.py', '--output',
                            container(timing)], build/'timing-database.log')
    if attempt is not None:
        from build_manifest import file_identity
        attempt.data['toolchain']['timing_database'] = [file_identity(timing/name, tool.ROOT) for name in ('xc7a35tcpg236.bin', 'timing-audit.json')]
        attempt.write()
    # The maintained recipe passes its full clock contract. Historical
    # experiments without JTAG retain their original two-clock gate.
    pack_args = (container(build), bitstream)
    if required_clocks is not None:
        pack_args += (json.dumps(required_clocks, sort_keys=True),)
    commands = (
        ('elaborate.sh', '/opt/PipelineC', container(entry), container(build),
         'boards/basys3/pins.xdc', 'xc7a35tcpg236-1', 'xc7a35tcpg236.bin', '--comb'),
        ('map.sh', container(build), str(seed), '--map-only'),
        ('route.sh', container(build), str(seed)),
        ('pack.sh', *pack_args),
    )
    for script, *args in commands:
        if script == 'pack.sh' and attempt is not None:
            evidence = phase('acceptance', lambda: raster_route_acceptance(build, required_clocks))
            record_acceptance(attempt, evidence)
        log = build/(Path(script).stem+'.log')
        print(f'{script} → {log}', flush=True)
        try:
            command(Path(script).stem, prefix + ['bash', container(build/script), *args], log)
        finally:
            if log.is_file():
                print(log.read_text(errors="replace")[-3000:], flush=True)


    if attempt is not None:
        attempt.stage('device-identity', lambda: acceptance.check_device(build/(bitstream+'.bit'), 'xc7a35tcpg236-1'))


def record_compiler(attempt, compiler):
    from build_manifest import git_bytes, file_identity
    compiler = Path(compiler)
    actual = git_bytes(compiler, 'rev-parse', 'HEAD').decode().strip()
    expected = attempt.data['toolchain']['pins']['pipelinec']['rev']
    if actual != expected or git_bytes(compiler, 'status', '--porcelain'):
        raise ValueError('Actual PipelineC checkout is not the clean pinned revision')
    attempt.data['toolchain']['pipelinec_revision'] = actual
    attempt.data['toolchain']['pipelinec_inputs'] = [file_identity(compiler/'src'/name, compiler)
        for name in ('pipelinec', 'pypeline.py', 'PY_TO_LOGIC.py', 'OPEN_TOOLS.py', 'pypeline_sim.py', 'AUTO_PIPELINE.py')]
    attempt.write()


def run_generic_named(tool, build, recipe, attempt):
    """Elaborate/sweep, map, route, accept, pack and publish a generic target."""
    options = attempt.data['options']
    board = tool.board_config(recipe.board)
    attempt.stage('podman', tool.ensure_podman)
    attempt.stage('nix-volume', tool.ensure_nix_volume)
    compiler = attempt.stage('compiler-checkout', tool.ensure_pipelinec)
    record_compiler(attempt, compiler)
    prefix = nix_prefix(tool, compiler)
    container = tool.container_design_path
    out = container(build)
    part, chipdb = board['fpga']['part'], board['fpga']['chipdb']
    constraints = options['constraints']
    def command(stage, *args):
        attempt.command(tool, stage, prefix + ['bash', container(GENERIC/(stage+'.sh')), *args],
                        log_path=build/(stage+'.log'))
    elaborate = ['/opt/PipelineC', container(recipe.entry), out, constraints, part, chipdb]
    if options['comb']:
        elaborate.append('--comb')
    command('elaborate', *elaborate)
    command('map', out)
    command('route', out, constraints, chipdb, str(options['seed']))
    top = build/'pipelinec/top'
    def accept():
        mapped = acceptance.top_module(acceptance.read_json(top/'top.json'))
        report = acceptance.read_json(top/'timing.json')
        required = dict(recipe.acceptance.clocks)
        clock_free = recipe.acceptance.clock_free
        if clock_free:
            acceptance.check_clock_free(mapped)
        matched = acceptance.check_setup(report, required, acceptance.generic_clock_resolver(mapped))
        log = (build/'route.log').read_text()
        evidence = acceptance.check_route(report, log, acceptance.read_json(top/'routed.json'), clock_free=clock_free)
        evidence['sequential_clock_coverage'] = acceptance.check_sequential_coverage(mapped, report, log)
        evidence['matched_clocks'] = matched
        evidence['timing_model'] = options['timing_model']
        evidence['mapped_device_resources'] = acceptance.check_basys3_resources(mapped)
        return evidence
    record_acceptance(attempt, attempt.stage('acceptance', accept))
    command('pack', out, constraints, part)
    def publish():
        bit = top/'top.bit'
        acceptance.check_device(bit, part)
        shutil.copy2(bit, build/(options['bitstream']+'.bit'))
    attempt.stage('device-identity-and-publish', publish)
