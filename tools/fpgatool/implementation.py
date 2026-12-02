"""Shared host-side implementation orchestration for named FPGA targets.

The raster-engine profile retains the physically qualified split OpenXC7
flow. Its mapping and acceptance checks are design-specific, not global
settings for arbitrary FPGA designs.
"""
from pathlib import Path
import json
import shutil

PROFILE = Path(__file__).resolve().parent / 'toolchain/raster-engine'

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
    prefix = tool.podman_base(pipelinec_dir=compiler)
    prefix[-1:-1] = ['--env', 'FPGA_TOOL_CHIPDB_DIR=/workspace/build/font-v2-timingdb']
    prefix += ['nix', '--extra-experimental-features', 'nix-command flakes',
               'develop', 'path:/workspace/toolchain', '--command']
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
        ('map.sh', container(build), str(seed)),
        ('pack.sh', *pack_args),
    )
    for script, *args in commands:
        log = build/(Path(script).stem+'.log')
        print(f'{script} → {log}', flush=True)
        try:
            command(Path(script).stem, prefix + ['bash', container(build/script), *args], log)
        finally:
            if log.is_file():
                print(log.read_text(errors="replace")[-3000:], flush=True)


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
    """Run the existing generic compiler flow with private output and explicit gates.

    The pinned generic backend does not establish full hold-analysis coverage.
    Do not publish a named success on the basis of its legacy setup-only gate.
    Task 9 owns the expanded implementation/timing profile.
    """
    options = attempt.data['options']
    board = tool.board_config(recipe.board)
    attempt.stage('podman', tool.ensure_podman)
    attempt.stage('nix-volume', tool.ensure_nix_volume)
    compiler = attempt.stage('compiler-checkout', tool.ensure_pipelinec)
    record_compiler(attempt, compiler)
    argv = tool.podman_base(pipelinec_dir=compiler) + [
        'nix', '--extra-experimental-features', 'nix-command flakes', 'develop',
        'path:/workspace/toolchain', '--command', 'bash', '/workspace/toolchain/build-pipelinec.sh',
        '/opt/PipelineC', tool.container_design_path(recipe.entry), tool.container_design_path(build),
        options['constraints'], board['fpga']['part'], board['fpga']['chipdb']]
    if options['comb']:
        argv.append('--comb')
    attempt.command(tool, 'implement', argv, log_path=build/'build.log')
    def acceptance():
        report = build/'pipelinec/top/open_tools_final.log'
        tool.validate_final_timing(report)
        # This flow cannot yet prove the recipe's complete zero-hold contract.
        # Leave intermediate evidence intact, but never publish a named bitstream.
        raise ValueError('generic OpenXC7 acceptance requires the explicit hold-coverage profile (task 9)')
    attempt.stage('acceptance', acceptance)
