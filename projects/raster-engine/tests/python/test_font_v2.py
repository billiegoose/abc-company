"""RFV2 format, independent reference, and real hardware lane adapter checks."""
import importlib.util
from pathlib import Path
import struct
import unittest
from fpga.font_v2 import FontImage, load_font
from tests.python.test_hardware import AVAILABLE, HardwareTests as _HardwareTests
from compiler.workspace import font_root


def changed_font(font, *, pattern=None, spacing=None, width=None, relocate_words=0):
    words = list(struct.unpack('<1064I', font.binary))
    if width is not None:
        for i in range(words[10]):
            pos = 40+words[5]+i
            words[pos] = (words[pos] & ~(31 << 26)) | (width << 26)
    if pattern is not None:
        for i in range(words[13]):
            pos = 40+words[9]+i
            words[pos] = (words[pos] & ~0x1fffff) | pattern
    if spacing is not None:
        words[14] = spacing
    if relocate_words:
        if words[4]//4+relocate_words > 1024:
            raise ValueError('Relocated fixture exceeds font BRAM')
        words[40:] = [0]*relocate_words+words[40:1064-relocate_words]
        words[4] += 4*relocate_words
        for i in range(5,10):
            words[i] += relocate_words
        for i in range(words[15]):
            words[24+2*i] += relocate_words << 16
    words[16] = 0
    words[16] = (-sum(words)) & 0xffffffff
    return FontImage(struct.pack('<1064I', *words))


class FontV2Tests(unittest.TestCase):
    def test_binary_matches_anana_font_independent_decoder(self):
        font = load_font()
        source = font_root() / 'src/v2_tools.py'
        if not source.exists():
            self.skipTest('requires sibling anana-regular for independent comparison')
        # Give relative imports a distinct package name to avoid affecting callers.
        import sys
        package = importlib.util.spec_from_file_location('raster_anana_reference', source.with_name('__init__.py'),
            submodule_search_locations=[str(source.parent)])
        module = importlib.util.module_from_spec(package)
        sys.modules[package.name] = module
        package.loader.exec_module(module)
        spec = importlib.util.spec_from_file_location(package.name+'.v2_tools', source)
        reference = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(reference)
        other = reference.FontImage(font.binary)
        self.assertEqual((font.mapping, font.metadata, font.rows, font.kerning),
                         (other.mapping, other.metadata, other.rows, other.kerning))
        self.assertGreater(len(font.metadata), 80)

    def test_chikarego2_production_profile_and_scene_binding(self):
        from fpga.demand_font36_image import pack_font
        from fpga.demand_layout import font_layout_signature
        from fpga.rounded_format import compile_rounded_scene
        font = load_font(font_root() / 'exports/ChiKareGo2-RFV2-v2.bin')
        signature = font_layout_signature(font)
        self.assertEqual(signature, 0x5afe51b5)
        self.assertNotEqual(signature, font_layout_signature(load_font()))
        self.assertEqual(len(pack_font(font).words), 968)
        scene = dict(width=1920, height=1080, palette=['#000000']+['#ffffff']*63,
            texts=[dict(id=1, x=10, y=10, w=500, h=32, layer=1, buffer_ptr=0)],
            textBuffers={'0': 'ChiKareGo2 café □ €'})
        image = compile_rounded_scene(scene, font, version=2)
        self.assertTrue(image.texts)
        self.assertEqual(image.font_layout, signature)
        self.assertEqual(image.to_bytes()[:4], b'RDC2')
        self.assertIn(ord('é'), font.mapping)
        self.assertNotIn(ord('€'), font.mapping)

    def test_alternate_font_cli_export_is_offline_only(self):
        import io
        import json
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from compiler import backend
        path = font_root() / 'exports/ChiKareGo2-RFV2-v2.bin'
        scene = dict(width=1920, height=1080, palette=['#000000']+['#ffffff']*63,
            texts=[dict(id=1, x=10, y=10, w=500, h=32, layer=1, buffer_ptr=0)],
            textBuffers={'0': 'ChiKareGo2'})
        original_export = backend.export
        with TemporaryDirectory() as directory, patch('sys.argv', ['backend.py', 'export', '--font', str(path)]), \
                patch('sys.stdin', io.StringIO(json.dumps({'scene': scene}))), \
                patch('sys.stdout', new_callable=io.StringIO) as output, \
                patch('compiler.backend.export', wraps=lambda scene, **kwargs: original_export(scene, directory, **kwargs)):
            self.assertEqual(backend.main(), 0)
            result = json.loads(output.getvalue())
            self.assertEqual(struct.unpack_from('<I', Path(result['path']).read_bytes(), 32)[0], 0x5afe51b5)
        with patch('sys.argv', ['backend.py', 'program', '--font', str(path)]), \
                patch('sys.stderr', new_callable=io.StringIO), patch('compiler.backend.program') as program:
            with self.assertRaises(SystemExit) as error:
                backend.main()
            self.assertEqual(error.exception.code, 2)
            program.assert_not_called()

    def test_scene_layout_uses_selected_asset_spacing(self):
        from fpga.scene_compile import compile_scene
        scene = dict(width=1920,height=1080,palette=['#000000']+['#ffffff']*63,
            texts=[dict(id=1,x=0,y=0,w=500,h=32,layer=1,buffer_ptr=0)],textBuffers={'0':'AAA'})
        old = load_font()
        new = changed_font(old, spacing=old.spacing+5)
        before, after = compile_scene(scene, old), compile_scene(scene, new)
        self.assertEqual([p.left for p in after.primitives],
                         [p.left+5*i for i,p in enumerate(before.primitives)])
        self.assertEqual([p.glyph for p in before.primitives], [p.glyph for p in after.primitives])

    def test_rounded_scene_upload_uses_builtin_font_binding(self):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from unittest.mock import patch
        from compiler.backend import program
        scene = dict(width=1920,height=1080,palette=['#000000']+['#ffffff']*63)
        with TemporaryDirectory() as directory, patch('compiler.backend.run_programmer',
                return_value=SimpleNamespace(returncode=1,stdout='',stderr='no board')) as run:
            result = program(scene, directory)
            command = run.call_args.args[0]
            self.assertEqual(Path(command[1]).name, 'program_assets.py')
            self.assertEqual(command[2], result['path'])
            self.assertEqual(Path(command[3]).name, 'Anana-Regular-v2.bin')
            self.assertEqual(len(command), 4)
            self.assertNotIn('fontFileName', result)
            self.assertEqual(Path(result['path']).read_bytes()[:4], b'RDC2')
            self.assertFalse(result['ok'])

    def test_font_programming_validates_before_requesting_live_reload(self):
        import io
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from compiler.tool import main
        with TemporaryDirectory() as directory:
            path = Path(directory)/'font.bin'
            path.write_bytes(load_font().binary)
            with patch('sys.argv', ['tool.py', 'program-font', '--font', str(path)]), \
                    patch('compiler.tool.subprocess.run') as run:
                self.assertEqual(main(), 0)
                command = run.call_args.args[0]
                self.assertEqual(command[1], 'program-file')
                self.assertEqual(command[command.index('--name')+1], 'Anana-Regular-v2.bin')
                self.assertEqual(command[command.index('--type')+1], 'font')
                run.reset_mock()
                invalid = bytearray(path.read_bytes())
                invalid[-1] ^= 1
                path.write_bytes(invalid)
                with patch('sys.stderr', new_callable=io.StringIO) as error:
                    self.assertEqual(main(), 1)
                    self.assertIn('checksum', error.getvalue())
                run.assert_not_called()

    def test_bad_header_checksum_tables_and_row_references_are_rejected(self):
        font = load_font()
        for index, value in ((0, 0), (6, 1024), (12, 2049), (14, 32), (15, 9), (17, 1), (25, 0)):
            words = list(struct.unpack('<1064I', font.binary))
            words[index] = value
            words[16] = 0
            words[16] = (-sum(words)) & 0xffffffff
            with self.subTest(word=index), self.assertRaises(ValueError):
                FontImage(struct.pack('<1064I', *words))
        broken = bytearray(font.binary)
        broken[-1] ^= 1
        with self.assertRaisesRegex(ValueError, 'checksum'):
            FontImage(broken)
        with self.assertRaises(ValueError):
            FontImage(font.binary[:-1])


@unittest.skipUnless(AVAILABLE, 'Requires Pypeline runtime on PYTHONPATH')
class FontV2HardwareTests(unittest.TestCase):
    setUp = _HardwareTests.setUp

    def test_all_glyph_rows_both_banks_mirroring_and_bubbles(self):
        from pypeline import sim_call, sim_zero
        from fpga.scene_font import make_scene_font, font_config
        from hardware.font_v2.loader import font_v2_load_t
        font = load_font()
        reader = make_scene_font(font)
        load = sim_zero(font_v2_load_t)._replace(ready=1, config=font_config(font))
        requests = [(gid << 5) | y for gid in range(len(font.rows)) for y in range(32)]
        expected = []
        index = 0
        for cycle in range(len(requests)*4+10):
            valid = cycle % 3 == 0 and cycle % 21 != 0 and index < len(requests)
            address = requests[index] if valid else 0
            if valid:
                index += 1
            out = sim_call(reader, load, address, int(valid))
            if valid:
                expected.append((cycle+9, font.rows[address >> 5][address & 31]))
            if out.valid:
                self.assertEqual((cycle, int(out.bits)), expected.pop(0))
        self.assertEqual(index, len(requests))
        self.assertFalse(expected)

    def test_loader_replaces_font_in_existing_bram_and_flushes_pending_rows(self):
        from pypeline import sim_call, sim_zero
        from fpga.scene_font import make_scene_font, font_config
        from hardware.font_v2.loader import consume_font_word, font_v2_load_t
        old = load_font()
        new = changed_font(old, pattern=0x155555, relocate_words=1)
        reader = make_scene_font(old)
        ready = sim_zero(font_v2_load_t)._replace(ready=1, config=font_config(old))
        # A readiness drop must discard the outstanding response.
        sim_call(reader, ready, old.mapping[ord('A')] << 5, 1)
        words = struct.unpack('<1064I', new.binary)
        status = sim_zero(font_v2_load_t)
        writes = 0
        for i in range(len(words)+6):
            out = sim_call(reader, status, 0, 0)
            self.assertFalse(out.valid)
            status = sim_call(consume_font_word, words[i] if i < len(words) else 0,
                              int(i < len(words)), 0, 0)
            writes += int(status.write_enable)
        self.assertEqual(writes, 1024)
        self.assertTrue(status.ready)
        self.assertFalse(status.error)
        gid = new.mapping[ord('A')]
        for y in range(32):
            sim_call(reader, status, (gid << 5) | y, 1)
            for cycle in range(9):
                out = sim_call(reader, status, 0, 0)
            self.assertTrue(out.valid)
            self.assertEqual(int(out.bits), new.rows[gid][y] & ((1 << ((new.metadata[gid] >> 26) & 31))-1))
