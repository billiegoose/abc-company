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
PARITY_CHECK = PROFILE.parent.parent/'pypeline_parity.py'
# The acceptance module lives with its toolchain inputs, which are already
# covered by the attempt source manifest.
sys.path.insert(0, str(GENERIC))
import acceptance


def check_recipe_device(path, part, recipe):
    if recipe.backend == 'fpgatool-vivado':
        acceptance.check_device(path, part, vivado=True)
    else:
        acceptance.check_device(path, part)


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


def check_rfv2_font_mapping(mapped, width):
    """Validate the actual mapped RFV2 font RAM write and read connections."""
    fonts = [(n,c) for n,c in mapped['cells'].items() if c['type'] == 'RAMB36E1' and 'font_v2_memory_clock' in n]
    if len(fonts) != 1:
        raise acceptance.TimingError('Expected exactly one RFV2 font BRAM')
    name, cell = fonts[0]
    widths = {k:int(cell['parameters'][k],2) for k in ('READ_WIDTH_A','READ_WIDTH_B','WRITE_WIDTH_A','WRITE_WIDTH_B')}
    # RAMB36 uses the physical 36-bit mode for both logical widths.
    if widths != {'READ_WIDTH_A':36,'READ_WIDTH_B':36,'WRITE_WIDTH_A':36,'WRITE_WIDTH_B':0}:
        raise acceptance.TimingError('Unexpected RFV2 font BRAM mode')
    lanes = {k:len([b for b in cell['connections'][k] if type(b) is int]) for k in ('DIADI','DIPADIP','DOADO','DOPADOP','DOBDO','DOPBDOP')}
    if lanes['DIADI'] + lanes['DIPADIP'] != width or (width == 36 and lanes['DIPADIP'] != 4):
        raise acceptance.TimingError('Unexpected RFV2 font write lane count')
    for data, parity in (('DOADO','DOPADOP'),('DOBDO','DOPBDOP')):
        if lanes[data] + lanes[parity] < width or (width == 36 and lanes[parity] != 4):
            raise acceptance.TimingError('Missing RFV2 font read data lanes')
    return {'cell':name,'logical_width':width,'physical_widths':widths,'connected_lanes':lanes}


def generic_route_acceptance(build, recipe):
    """Recompute the same timing and mapping gates at build and reuse."""
    top = build/'pipelinec/top'
    mapped = acceptance.top_module(acceptance.read_json(top/'top.json'))
    report = acceptance.read_json(top/'timing.json')
    required = dict(recipe.acceptance.clocks)
    clock_free = recipe.acceptance.clock_free
    corrected = recipe.implementation.timing_model == 'rfv2-corrected'
    if clock_free:
        acceptance.check_clock_free(mapped)
    generic = acceptance.generic_clock_resolver(mapped)
    def resolve(role, mhz, clocks):
        if role in ('jtag_drck', 'jtag_update'):
            suffix = '.' + role.removeprefix('jtag_')
            return sorted(name for name in clocks if name.endswith(suffix) and '.fpgatool_board_basys3_jtag_flash_live_command_' in name)
        return generic(role, mhz, clocks)
    matched = acceptance.check_setup(report, required, resolve)
    if 'jtag_drck' in matched or 'jtag_update' in matched:
        if not {'jtag_drck', 'jtag_update'} <= matched.keys() or matched['jtag_drck'].rsplit('.',1)[0] != matched['jtag_update'].rsplit('.',1)[0]:
            raise acceptance.TimingError('JTAG clocks must belong to one command bridge')
    log = (build/'route.log').read_text()
    routed = acceptance.read_json(top/'routed.json')
    evidence = acceptance.check_route(report, log, routed, clock_free=clock_free)
    if 'standard-pins' in recipe.acceptance.checks:
        board_xdc = PROFILE.parent.parent/'boards/basys3/pins.xdc'
        evidence['standard_pins'] = acceptance.check_standard_pads(recipe.id, mapped, acceptance.top_module(routed), board_xdc.read_text(), (top/'package_pins.csv').read_text())
    if 'flash-pins' in recipe.acceptance.checks:
        evidence['flash_pins'] = acceptance.check_flash_pads(mapped, acceptance.top_module(routed), (top/'package_pins.csv').read_text())
        evidence['flash_packed_features'] = acceptance.check_flash_packed_features((top/'top.fasm').read_text())
    if 'memory-pins' in recipe.acceptance.checks:
        from raster_memory_contract import check
        evidence['memory_pins'] = check(mapped)
    if 'buffer-bram-inputs' in recipe.implementation.transforms:
        from transforms import check_buffering
        evidence['bram_transform'] = check_buffering(top, routed, recipe.implementation)
    if 'pad-bram-data-lanes' in recipe.implementation.transforms:
        from transforms import check_padding
        evidence['bram_padding'] = check_padding(top, recipe.implementation)
    if 'normalize-xc7' in recipe.implementation.transforms:
        from transforms import check_normalization
        evidence['normalization'] = check_normalization(top, recipe.implementation)
    if recipe.implementation.verify:
        board_xdc = PROFILE.parent.parent/'boards/basys3/pins.xdc'
        evidence['pins'] = acceptance.check_indicator_pads(
            acceptance.top_module(routed), board_xdc.read_text(), (top/'package_pins.csv').read_text())
    evidence['sequential_clock_coverage'] = acceptance.check_sequential_coverage(mapped, report, log, raster=corrected and 'jtag_drck' in required)
    evidence['matched_clocks'] = matched
    evidence['timing_model'] = recipe.implementation.timing_model
    evidence['mapped_device_resources'] = acceptance.check_basys3_resources(mapped)
    if corrected and any(c['type'] == 'DSP48E1' for c in mapped['cells'].values()):
        raise acceptance.TimingError('Corrected timing model does not qualify arbitrary DSP usage')
    if recipe.id in ('fpgatool/uart-font-rfv2', 'fpgatool/uart-font-rfv2-packed'):
        width = 36 if recipe.id.endswith('-packed') else 32
        evidence['font_bram'] = check_rfv2_font_mapping(mapped, width)
    return evidence


def run_openxc7_phase(tool, compiler, build, attempt, reservation, volumes, environment, stage, *args):
    from bounded_podman import BoundedWorkspace, run_bounded
    from vivado_backend import offline_nix_prefix
    name = f'abc-openxc7-{build.name}-{stage}'
    scratch = BoundedWorkspace(build, name)
    out = tool.container_design_path(build)
    argv = offline_nix_prefix(tool, compiler, environment, name=name)
    argv[argv.index(f'{tool.ROOT}:/workspace')] += ':ro'
    argv[argv.index('/workspace')] = out
    argv[2:2] = ['--init', '--log-driver=none', '--read-only', '--read-only-tmpfs=false',
                 '--security-opt', 'label=disable', '--security-opt', 'no-new-privileges',
                 '--cap-drop=all', '--userns=keep-id:uid=1000,gid=1000', '--user=1000:1000',
                 '--env', 'HOME=/tmp', '--env', 'TMPDIR=/tmp', *scratch.mounts(out)]
    argv += ['timeout', '-k', '10', '900', *args]
    log = build/(stage+'.log')

    def execute():
        run_bounded(argv, log, scratch, name, reservation, volumes, seconds=930).check_returncode()

    return attempt.stage(stage, execute, argv=argv, log=log)


def run_generic_named(tool, build, recipe, attempt, *, reservation=None, entry=None):
    """Elaborate/sweep, map, route, accept, pack and publish a generic target."""
    options = attempt.data['options']
    board = tool.board_config(recipe.board)
    if reservation is not None:
        from vivado_backend import (COMPILER_CHECKOUT_BYTES, PODMAN_START_BYTES, check_storage,
                                    nix_profile, podman_storage, require_nix_closure)
        volumes = podman_storage()
        check_storage(reservation, PODMAN_START_BYTES, build, *volumes)
    attempt.stage('podman', tool.ensure_podman)
    if reservation is None:
        attempt.stage('nix-volume', tool.ensure_nix_volume)
    else:
        profile = nix_profile(tool)
        environment = attempt.stage('nix-closure', lambda: require_nix_closure(
            tool, build, reservation, volumes, profile))
        attempt.data['toolchain']['openxc7_nix_environment'] = {'profile': profile, 'store_path': environment}
        check_storage(reservation, COMPILER_CHECKOUT_BYTES, build, tool.CACHE_DIR)
    compiler = attempt.stage('compiler-checkout', tool.ensure_pipelinec)
    record_compiler(attempt, compiler)
    if reservation is None:
        prefix = nix_prefix(tool, compiler)
    container = tool.container_design_path
    out = container(build)
    if options['timing_model'] == 'rfv2-corrected':
        from build_manifest import file_identity
        timing = build/'corrected-timingdb'
        attempt.command(tool, 'timing-database', prefix + ['python3', 'scripts/build_font_v2_timing_db.py', '--output', container(timing)], log_path=build/'timing-database.log')
        # Retain actual regular files; the generated part alias is a symlink.
        attempt.data['toolchain']['timing_database'] = [file_identity(timing/name, build) for name in ('chipdb-xc7a50t.bin','timing-audit.json')]
        attempt.write()
        prefix = nix_prefix(tool, compiler)
        # Set after nix develop so the default shell export cannot override it.
        prefix += ['env', 'FPGA_TOOL_CHIPDB_DIR='+container(timing)]
    part, chipdb = board['fpga']['part'], board['fpga']['chipdb']
    constraints = options['constraints']
    def run(stage, *args):
        if reservation is not None:
            return run_openxc7_phase(tool, compiler, build, attempt, reservation, volumes, environment,
                                     stage, *args)
        return attempt.command(tool, stage, prefix + list(args),
                        log_path=build/(stage+'.log'))

    def command(stage, *args):
        run(stage, 'bash', container(GENERIC/(stage+'.sh')), *args)
    elaborate = ['/opt/PipelineC', container(entry if entry is not None else recipe.entry), out, constraints, part, chipdb]
    if options['comb']:
        elaborate.append('--comb')
    if recipe.implementation.fixed_elaboration:
        elaborate.append('--fixed-only')
    command('elaborate', *elaborate)
    if recipe.implementation.verify:
        run('verify-rtl', 'python3', container(PARITY_CHECK), out, recipe.implementation.verify, 'openxc7')
    impl = recipe.implementation
    from transforms import config_for
    map_config = config_for(impl)
    command('map', out, *([json.dumps(map_config)] if impl.transforms else []))
    pin_audit = (part,) if recipe.implementation.verify or 'flash-pins' in recipe.acceptance.checks else ()
    command('route', out, constraints, chipdb, str(options['seed']), *pin_audit)
    top = build/'pipelinec/top'
    if 'flash-pins' in recipe.acceptance.checks:
        command('pack', out, constraints, part)
        record_acceptance(attempt, attempt.stage('acceptance', lambda: generic_route_acceptance(build, recipe)))
    else:
        record_acceptance(attempt, attempt.stage('acceptance', lambda: generic_route_acceptance(build, recipe)))
        command('pack', out, constraints, part)
    def publish():
        bit = top/'top.bit'
        acceptance.check_device(bit, part)
        shutil.copy2(bit, build/(options['bitstream']+'.bit'))
    attempt.stage('device-identity-and-publish', publish)
