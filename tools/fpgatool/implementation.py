"""Shared host-side implementation orchestration for named FPGA targets.

The raster-engine profile retains the physically qualified split OpenXC7
flow. Its mapping and acceptance checks are design-specific, not global
settings for arbitrary FPGA designs.
"""
from pathlib import Path
import json
import shutil

PROFILE = Path(__file__).resolve().parent / 'toolchain/raster-engine'

def run_raster_openxc7(tool, build, entry, seed, bitstream, *, buffer_bram_inputs=False, required_clocks=None):
    if buffer_bram_inputs:
        (build/'buffer-bram-inputs.json').write_text('{}\n')
    tool.ensure_podman()
    tool.ensure_nix_volume()
    compiler = tool.ensure_pipelinec()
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
        tool.run(prefix+['python3', 'scripts/build_font_v2_timing_db.py', '--output',
                            container(timing)], log_path=build/'timing-database.log')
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
            tool.run(prefix + ['bash', container(build/script), *args], log_path=log)
        finally:
            print(log.read_text()[-3000:], flush=True)
