import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from compiler.engine import initial_palette, iter_scanlines
from compiler.backend import program
from fpga.format import FLASH_BASE, HEIGHT, RUNS_OFFSET, WIDTH
from fpga.image import RomImage, bake, decode
from compiler.tool import read_timing, verify_data_lanes, verify_dynamic_build
from compiler.workspace import fpgatool_command


class ImageTests(unittest.TestCase):
    def test_demand_qualification_rejects_hold_failure_even_when_frequency_passes(self):
        from compiler.demand_tool import audit
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report = root/'pipelinec/top/open_tools_final.log'
            report.parent.mkdir(parents=True)
            report.with_name('top.json').write_text(json.dumps({'modules': {}}))
            with patch('compiler.tool.read_timing', return_value={'pixel': 'passed'}), \
                    patch('compiler.tool.verify_data_lanes', return_value={}):
                report.write_text("Warning: Hold/min time violation for clock 'posedge clk_148p5':\n")
                with self.assertRaisesRegex(ValueError, 'hold-time'):
                    audit(root)
                report.write_text('No timing violations\n')
                clocks, memory = audit(root)
                self.assertEqual(clocks, {'pixel': 'passed'})
                self.assertEqual(memory['dsp_blocks'], 0)

    def scene(self):
        return dict(width=WIDTH, height=HEIGHT, palette=initial_palette(), shapes=[],
                    paletteEvents=[], texts=[], textBuffers={})

    def test_amber_binary_replays_all_reference_pixels(self):
        root = Path(__file__).resolve().parents[2]
        source = ('import {compileScene} from "./shared/scene-model.js"; '
                  'console.log(JSON.stringify(compileScene(await Bun.file("testdata/qualified-scenes/amber-components.json").json())));')
        scene = json.loads(subprocess.check_output(['bun', '-e', source], cwd=root, text=True))
        image = bake(scene)
        self.assertEqual(len(image.runs), 33132)
        restored = decode(image.to_bytes())
        for frame in iter_scanlines(scene):
            self.assertEqual(restored.scanline(frame['y']), frame['row'])

    def test_rejects_bad_header_checksum_and_nonmonotonic_runs(self):
        original = bytearray(bake(self.scene()).to_bytes())
        for index in (0, 4, 8, 12, RUNS_OFFSET):
            data = original.copy()
            data[index] ^= 1
            with self.assertRaises(ValueError):
                decode(data)
        image = RomImage((0,)*64, (0,)*HEIGHT, ((10 << 6), (9 << 6), (WIDTH << 6)))
        with self.assertRaisesRegex(ValueError, 'Invalid run'):
            decode(image.to_bytes())

    def test_unsupported_scene_fails_before_programming(self):
        for changes in ({'width': 1280, 'height': 720},
                        {'width': 1920, 'height': 720},
                        {'width': 1280, 'height': 1080},
                        {'paletteEvents': [{'y': 1, 'layer': 1, 'color': '#ffffff'}]}):
            with patch('compiler.backend.run_programmer') as run:
                with self.assertRaises(ValueError):
                    program(dict(self.scene(), **changes))
                run.assert_not_called()

    def test_program_uses_named_rdc2_file_and_retains_binary_after_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch('compiler.backend.run_programmer', return_value=subprocess.CompletedProcess([], 1, '', 'No device')) as run:
                result = program(self.scene(), directory)
            self.assertFalse(result['ok'])
            self.assertTrue(Path(result['path']).is_file())
            data = Path(result['path']).read_bytes()
            self.assertEqual(data[:4], b'RDC2')
            self.assertEqual(struct.unpack_from('<I', data, 4)[0], WIDTH | HEIGHT << 16)
            command = run.call_args.args[0]
            self.assertEqual(Path(command[1]).name, 'program_assets.py')
            self.assertEqual(command[2], result['path'])
            self.assertEqual(Path(command[3]).name, 'Anana-Regular-v2.bin')
            self.assertEqual(len(command), 4)

    def test_final_timing_checks_padded_clock_names_and_last_routed_result(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'timing.log'
            base=("Info: Max frequency for clock 'system': 152.25 MHz (PASS at 100.00 MHz)\n"
                  "Info: Max frequency for clock        'pixel': 172.83 MHz (PASS at 148.50 MHz)\n")
            path.write_text(base)
            self.assertEqual(read_timing(path)['pixel']['achieved_mhz'],172.83)
            # Clock generation alone has no timed 100 MHz register path.
            path.write_text(base.splitlines(keepends=True)[1])
            self.assertEqual(set(read_timing(path)), {'pixel'})
            path.write_text(base.splitlines(keepends=True)[0])
            with self.assertRaisesRegex(ValueError, 'required pixel clock'):
                read_timing(path)
            path.write_text(base+"Warning: Max frequency for clock        'pixel': 139.16 MHz (FAIL at 148.50 MHz)\n")
            with self.assertRaisesRegex(ValueError,'failed'):
                read_timing(path)

    def test_mapped_memory_check_rejects_payload_on_parity_inputs_or_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'mapped.json'
            cells = {f'core.{bank}_ram': {'type': 'RAMB36E1', 'connections':
                     {'DIPADIP': ['0']*4, 'DIPBDIP': ['0']*4, 'DOPBDOP': [100+i]},
                     'port_directions': {'DIPADIP': 'input', 'DIPBDIP': 'input', 'DOPBDOP': 'output'}}
                     for i, bank in enumerate(('run_low', 'run_mid', 'run_high'))}
            def write():
                path.write_text(json.dumps({'modules': {'top': {'cells': cells}}}))
            write()
            self.assertEqual(verify_data_lanes(path)['parity_payload_bits'], 0)
            # The two 2K-entry dynamic buffers can map to 18K primitives.
            cells['core.run_high_ram']['type'] = 'RAMB18E1'
            write()
            self.assertEqual(verify_data_lanes(path)['parity_payload_bits'], 0)
            cells['core.run_low_ram']['connections']['DIPADIP'][0] = 42
            write()
            with self.assertRaisesRegex(ValueError, 'parity input'):
                verify_data_lanes(path)
            cells['core.run_low_ram']['connections']['DIPADIP'][0] = '0'
            cells['consumer'] = {'type': 'LUT1', 'connections': {'I0': [100]}, 'port_directions': {'I0': 'input'}}
            write()
            with self.assertRaisesRegex(ValueError, 'parity output'):
                verify_data_lanes(path)
            del cells['consumer']
            cells['core.run_low_ram']['connections']['CASCADEINA'] = [42]
            write()
            with self.assertRaisesRegex(ValueError, 'native BRAM cascade'):
                verify_data_lanes(path)
            del cells['core.run_low_ram']['connections']['CASCADEINA']
            cells['core.y_rows_ram'] = {'type': 'RAMB36E1',
                'connections': {'DIPADIP': [42], 'DOPBDOP': [200]},
                'port_directions': {'DIPADIP': 'input', 'DOPBDOP': 'output'}}
            write()
            self.assertEqual(verify_data_lanes(path)['audit_scope'], 'run_banks')
            with self.assertRaisesRegex(ValueError, 'parity input'):
                verify_data_lanes(path, all_memories=True)
            cells['core.y_rows_ram']['connections']['DIPADIP'] = ['0']
            cells['consumer'] = {'type': 'LUT1', 'connections': {'I0': [200]},
                                 'port_directions': {'I0': 'input'}}
            write()
            with self.assertRaisesRegex(ValueError, 'parity output'):
                verify_data_lanes(path, all_memories=True)

    def test_scene_audit_allows_only_the_upstream_font_parity_mapping(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'mapped.json'
            cells = {f'core.{bank}_ram': {'type': 'RAMB18E1', 'connections':
                     {'DIPADIP': ['0']*2, 'DIPBDIP': ['0']*2}}
                     for bank in ('run_low', 'run_mid', 'run_high')}
            font = {'type': 'RAMB36E1', 'parameters':
                    {key: format(value, '032b') for key, value in
                     (('READ_WIDTH_A', 36), ('READ_WIDTH_B', 36),
                      ('WRITE_WIDTH_A', 36), ('WRITE_WIDTH_B', 0))},
                    'connections': {'DIADI': list(range(29))+['0']*3,
                        'DIPADIP': [29, 30, 31, '0'], 'DIBDI': ['0']*32,
                        'DIPBDIP': ['0']*4, 'DOPBDOP': [100, 101, 102, 103]}}
            cells['core.ram_scene_font_py_l1.ram_mem.0.0'] = font
            cells['font_reader'] = {'type': 'LUT3',
                'connections': {'I': [100, 101, 102]}, 'port_directions': {'I': 'input'}}
            def write():
                path.write_text(json.dumps({'modules': {'top': {'cells': cells}}}))
            write()
            result = verify_data_lanes(path, all_memories=True)
            self.assertEqual((result['font_bram36_blocks'], result['font_parity_payload_bits'],
                              result['scene_parity_payload_bits']), (1, 3, 0))
            font['connections']['DIPBDIP'][0] = 42
            write()
            with self.assertRaisesRegex(ValueError, 'font BRAM mapping'):
                verify_data_lanes(path, all_memories=True)
            font['connections']['DIPBDIP'][0] = '0'
            cells['core.run_low_ram']['connections']['DIPADIP'][0] = 42
            write()
            with self.assertRaisesRegex(ValueError, 'parity input'):
                verify_data_lanes(path, all_memories=True)

    def test_dynamic_programming_requires_the_verified_producer_and_bitstream(self):
        import hashlib
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            with self.assertRaisesRegex(ValueError, 'Build and verify'):
                verify_dynamic_build(directory, 'stripes')
            bitstream = directory/'raster_dynamic.bit'
            bitstream.write_bytes(b'verified bitstream')
            (directory/'producer.json').write_text(json.dumps({
                'producer': 'stripes', 'bitstream_sha256': hashlib.sha256(bitstream.read_bytes()).hexdigest()}))
            verify_dynamic_build(directory, 'stripes')
            with self.assertRaisesRegex(ValueError, 'differs'):
                verify_dynamic_build(directory, 'rectangle')
            bitstream.write_bytes(b'different bitstream')
            with self.assertRaisesRegex(ValueError, 'differs'):
                verify_dynamic_build(directory, 'stripes')


if __name__ == '__main__':
    unittest.main()
