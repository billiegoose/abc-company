"""Pure raster source and asset staging shared by host and Nix preparation."""
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT
HARDWARE = ROOT / 'firmware'

HARDWARE_SOURCES = {'__init__.py', 'board.py', 'format.py', 'image.py', 'loader.py', 'scanout.py',
    'diagnostics.py', 'top.py', 'capture.py', 'boot_capture.py', 'pingpong.py',
    'dynamic.py', 'dynamic_config.py', 'procedural_y.py', 'dynamic_top.py', 'dynamic_capture.py',
    'demand_text.py', 'demand_x.py', 'demand_y.py', 'demand_compile.py', 'demand_producer.py', 'compositor.py', 'font_v2.py', 'scene_font.py', 'scene_compile.py', 'scene_memory.py', 'scene_loader.py', 'scene_y.py',
    'scene_dynamic.py', 'scene_live.py', 'scene_assets.py', 'asset_probe.py', 'scene_top.py', 'scene_capture.py', 'scene_boot_capture.py', 'scene_diagnostics.py'}

HARDWARE_SOURCES |= {p.name for p in (ROOT/'fpga').glob('demand*.py') if p.name != 'demand_tool.py'}
HARDWARE_SOURCES |= {'endpoint_frontier.py', 'endpoint_sort.py', 'geometry_memory.py', 'rounded_format.py', 'composition_cost.py', 'rounded_assets.py'}


def stage_sources(directory):
    """Populate an explicit destination from this project's source assets."""
    package = directory/'fpga'
    package.mkdir(parents=True, exist_ok=True)
    fonts = directory/'fonts'
    fonts.mkdir(exist_ok=True)
    canonical_font = ROOT.parent/'font/exports/Anana-Regular-v2.bin'
    shutil.copy2(canonical_font if canonical_font.is_file() else ROOT/'fonts/Anana-Regular-v2.bin',
                 fonts/'Anana-Regular-v2.bin')
    shutil.copy2(ROOT/'scene-font-metrics.json', directory/'scene-font-metrics.json')
    # Host-side scene validation and staged tests use the same text/layout
    # helpers as the simulator, rather than depending on a sibling mount.
    for name in ('anana_font_data.py', 'anana_unicode_data.py', 'binary_text.py', 'engine.py', 'python_backend.py'):
        source = ROOT/'compiler'/name
        text = source.read_text().replace('from compiler.', 'from ').replace('from compiler import ', 'import ')
        if source.name == 'engine.py':
            text = text.replace("(Path(__file__).resolve().parents[1]/'demo-scene.json')", "Path(__file__).with_name('demo-scene.json')")
        (directory/source.name).write_text(text)
    digest=hashlib.sha256()
    for source in sorted((ROOT/'fpga').glob('*.py')):
        destination = package/source.name
        destination.write_text(source.read_text().replace('from compiler.', 'from ').replace('from compiler import ', 'import '))
        # Nix source files are read-only; staged firmware is a writable copy
        # that the canonical overlay may replace. Never change the input.
        destination.chmod(destination.stat().st_mode | 0o200)
        if source.name in HARDWARE_SOURCES:
            digest.update(source.name.encode()+destination.read_bytes())
    setup = ('import sys\nfrom pathlib import Path\n'
             'sys.path[:0] = [str(Path(__file__).resolve().parents[5]/p) for p in ("hardware/python", "hardware/boards/basys3/python", "projects/anana-i")]\n')
    for filename, module in [('raster_rom.py', 'top'), ('raster_capture.py', 'capture'),
                             ('raster_boot_capture.py', 'boot_capture'),
                             ('raster_dynamic.py', 'dynamic_top'),
                             ('raster_dynamic_capture.py', 'dynamic_capture'),
                             ('raster_scene.py', 'scene_top'),
                             ('raster_asset_probe.py', 'asset_probe'),
                             ('raster_scene_capture.py', 'scene_capture'),
                             ('raster_scene_boot_capture.py', 'scene_boot_capture'),
                             ('raster_demand_capture.py', 'demand_capture'),
                             ('raster_demand.py', 'demand_top'),
                             ('raster_demand_boot_capture.py', 'demand_boot_capture')]:
        (directory/filename).write_text(setup+f'from fpga.{module} import *\n# source: {digest.hexdigest()}\n')


# The generated compiler package deliberately retains its qualified module names.
# Checkout imports, by contrast, always name the production variant explicitly.
PRODUCTION_MODULES = (
    'demand_capture', 'demand_fixed_banks', 'demand_fixed_profile',
    'demand_pixels', 'demand_row_handoff', 'endpoint_frontier',
    'fixed_components_clock', 'moving_scanout', 'rounded_top',
)


def stage_production_modules(directory):
    for name in PRODUCTION_MODULES:
        source = HARDWARE/'fpga'/(name+'.py')
        destination = directory/'fpga'/source.name
        destination.write_text(source.read_text().replace('from firmware.fpga.', 'from fpga.').replace('from compiler.', 'from ').replace('from compiler import ', 'import '))


def overlay_firmware(directory, build, font, *, rdc2, legacy=False, reserved=False):
    stage_production_modules(directory)
    source = directory/'fpga/rounded_top.py'
    if legacy:
        shutil.copy2(PROJECT/'experiments/amber-components/legacy_rounded_top.py', source)
        if font is not None:
            (directory/'fpga/font.bin').write_bytes(font.binary)
        text = source.read_text()
        assert text.count('ROUNDED_VERSION = 1') == 1
        if rdc2:
            text = text.replace('ROUNDED_VERSION = 1', 'ROUNDED_VERSION = 2')
        compile(text, str(source), 'exec')
        source.write_text(text)
    elif font is not None or not rdc2:
        raise ValueError('Canonical firmware requires runtime assets and RDC2')
    if not reserved:
        build.mkdir(parents=True, exist_ok=False)
    (build/'live-rounded.json').write_text(json.dumps(dict(version=2 if rdc2 else 1))+'\n')
    entry = directory/'raster_rounded.py'
    entry.write_text('import sys\nfrom pathlib import Path\n'
                     'sys.path[:0] = [str(Path(__file__).resolve().parents[5]/p) for p in ("hardware/python", "hardware/boards/basys3/python", "projects/anana-i")]\n'
                     'from fpga.rounded_top import *\n')
    return directory, entry


def prepare_immutable(directory, metadata):
    """Same runtime overlay, without checkout-local attempt discovery."""
    stage_sources(directory)
    _, entry = overlay_firmware(directory, metadata, None, rdc2=True)
    (metadata / 'staged-vbi.json').write_text('{}\n')
    (metadata / 'runtime-font.json').write_text('{"mode":"hot"}\n')
    return entry
