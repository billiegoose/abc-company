"""Shared implementation acceptance and the retained raster experiment adapter.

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


def run_raster_openxc7(tool, build, entry, seed, bitstream, *, buffer_bram_inputs=False, required_clocks=None):
    if buffer_bram_inputs:
        (build/'buffer-bram-inputs.json').write_text('{}\n')
    tool.ensure_podman()
    tool.ensure_nix_volume()
    compiler = tool.ensure_pipelinec()
    timing = tool.BUILD_ROOT/'font-v2-timingdb'
    for name in ('elaborate.sh', 'map.sh', 'route.sh', 'pack.sh', 'prepare_mapping.py', 'check_timing.py'):
        shutil.copy2(PROFILE/name, build/name)
    prefix = nix_prefix(tool, compiler, corrected=True)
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
        ('map.sh', container(build), str(seed), '--map-only'),
        ('route.sh', container(build), str(seed)),
        ('pack.sh', *pack_args),
    )
    for script, *args in commands:
        log = build/(Path(script).stem+'.log')
        print(f'{script} → {log}', flush=True)
        try:
            tool.run(prefix + ['bash', container(build/script), *args], log_path=log)
        finally:
            if log.is_file():
                print(log.read_text(errors="replace")[-3000:], flush=True)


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
    lane_checks = {'raster-run-lanes', 'raster-scene-lanes', 'raster-demand-lanes'}.intersection(recipe.acceptance.checks)
    if lane_checks:
        if len(lane_checks) != 1:
            raise acceptance.TimingError('ambiguous raster memory lane contract')
        from raster_lane_contract import verify_data_lanes
        evidence['raster_lanes'] = verify_data_lanes({'modules': {'top': mapped}},
            all_memories='raster-run-lanes' not in lane_checks,
            packet_mode='raster-demand-lanes' in lane_checks)
    entrant_checks = {'entrant-wide-memory', 'entrant-split-memory'}.intersection(recipe.acceptance.checks)
    if entrant_checks:
        if len(entrant_checks) != 1:
            raise acceptance.TimingError('ambiguous entrant memory contract')
        from entrant_memory_contract import check
        evidence['entrant_memory'] = check(mapped, split='entrant-split-memory' in entrant_checks)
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
    return evidence
