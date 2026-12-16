"""Workspace commands for the demand-driven RD03 / RFV2 target."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

from compiler.workspace import fpgatool_command
from fpga.font_v2 import load_font, DEFAULT_FONT, FONT_FILENAME
from fpga.demand_compile import compile_scene, decode_scene, FILENAME
from fpga.demand_layout import font_layout_signature

ROOT = Path(__file__).resolve().parents[1]
TARGET = 'raster_demand'


def audit(directory):
    from compiler.tool import read_timing, verify_data_lanes
    report = directory/'pipelinec/top/open_tools_final.log'
    clocks = read_timing(report)
    if 'Warning: Hold/min time violation' in report.read_text():
        raise ValueError('Demand target has reported hold-time violations')
    memory = verify_data_lanes(report.with_name('top.json'), all_memories=True, packet_mode=True)
    design = json.loads(report.with_name('top.json').read_text())
    dsps = sum(cell['type'].startswith('DSP48') for module in design['modules'].values()
               for cell in module.get('cells', {}).values())
    if dsps:
        raise ValueError('The isolated RFV2 timing profile does not qualify DSP timing')
    memory['dsp_blocks'] = dsps
    return clocks, memory


def scene_bytes(args, font):
    if args.binary:
        binary = args.binary.read_bytes()
        image = decode_scene(binary)
        if image.texts and image.font_layout != font_layout_signature(font):
            raise ValueError('RD03 line ranges require the font layout used for export')
        return binary
    script = ('import {compileScene} from "./shared/scene-model.js"; '
              'console.log(JSON.stringify(compileScene(await Bun.file(process.argv[1]).json())));')
    spec = json.loads(subprocess.check_output(['bun', '-e', script, str(args.scene.resolve())], cwd=ROOT, text=True))
    return compile_scene(spec, font).to_bytes()


def run(args):
    from compiler.tool import stage
    font = load_font(args.font)
    if args.action == 'program-font':
        subprocess.run([fpgatool_command(), 'program-file', str((args.font or DEFAULT_FONT).resolve()),
            '--board', 'basys3', '--name', FONT_FILENAME, '--type', 'font', '--reload-timeout', '15'], check=True)
        return 0
    if args.action == 'export':
        from compiler.backend import OUTPUT
        import tempfile
        binary = scene_bytes(args, font)
        image = decode_scene(binary)
        OUTPUT.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(prefix='d-programs-', suffix='.bin', dir=OUTPUT, delete=False) as stream:
            stream.write(binary)
            name = stream.name
        print(json.dumps(dict(path=name, filename=Path(name).name, engine='demand',
            fileName=FILENAME, fontFileName=FONT_FILENAME, bytes=len(binary),
            nodes=len(image.edges)//2, textObjects=len(image.texts), codepoints=len(image.codepoints)), indent=2))
        return 0
    root, staging = stage(args.action+'-demand'+('-boot' if args.boot else ''))
    directory = root/'build/basys3'/TARGET
    if args.action == 'sim':
        from compiler.hdl_capture import capture
        from compiler.demand_verify import compare
        binary = scene_bytes(args, font)
        (staging/'fpga/demand-scene.bin').write_bytes(binary)
        (staging/'fpga/font.bin').write_bytes(font.binary)
        entry = staging/('raster_demand_boot_capture.py' if args.boot else 'raster_demand_capture.py')
        entry.write_text(entry.read_text()+f'# scene: {hashlib.sha256(binary).hexdigest()}\n# font: {hashlib.sha256(font.binary).hexdigest()}\n')
        screenshot = ROOT/'fpga/build'/('demand-boot-simulation.png' if args.boot else 'demand-simulation.png')
        capture(root, entry, screenshot, timeout=600)
        print(compare(binary, screenshot, font))
    raise ValueError('Retired demand board workflow; use raster-engine/runtime')
