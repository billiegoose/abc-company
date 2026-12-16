from pathlib import Path
import struct
import unittest

from fpga.demand_compile import (compile_scene, decode_scene, unpack_text,
                                 CODEPOINTS_OFFSET, MAX_NODES)


def scene(texts=(), shapes=(), buffers=None):
    return dict(width=1920, height=1080, palette=['#000000']+['#ffffff']*63,
                texts=list(texts), shapes=list(shapes), textBuffers=buffers or {})


class DemandCompileTests(unittest.TestCase):
    def test_fixed_radius_admission_rejects_unsupported_geometry(self):
        from fpga.demand_fixed_compile import compile_fixed_scene
        from fpga.font_v2 import load_font

        rounded = dict(x=40, y=0, w=16, h=16, layer=3, radius=8)
        font = load_font()
        for invalid, reason in [
            (dict(rounded, radius=7), 'uniform radius 8'),
            (dict(rounded, x=-1), 'inside the viewport'),
            (dict(rounded, h=15), 'at least 16'),
        ]:
            with self.subTest(rectangle=invalid):
                with self.assertRaisesRegex(ValueError, reason):
                    compile_fixed_scene(scene(shapes=[invalid]), font)

    def test_fixed_radius_admission_rejects_dense_frontier(self):
        from fpga.demand_fixed_compile import compile_fixed_scene
        from fpga.font_v2 import load_font

        rounded = dict(x=40, y=0, w=16, h=16, layer=3, radius=8)
        with self.assertRaisesRegex(ValueError, 'exceeds 16 pending edges on row 1'):
            compile_fixed_scene(scene(shapes=[rounded] * 17), load_font())

    def test_roundtrip_contains_raw_unicode_and_text_descriptors_not_glyphs(self):
        text = dict(x=-3, y=-2, w=300, h=80, layer=8, buffer_ptr='a')
        image = compile_scene(scene([text], buffers={'a': 'AV─😀\nB'}))
        self.assertEqual(decode_scene(image.to_bytes()), image)
        self.assertEqual(image.codepoints, tuple(map(ord, 'AV─😀\nB')))
        self.assertEqual(len(image.edges), 4)
        self.assertEqual([unpack_text(word) for word in image.texts], [
            dict(first=0, end=4, left=-3, top=-2, width=67, layer=8),
            dict(first=5, end=6, left=-3, top=30, width=15, layer=8),
        ])
        self.assertEqual(image.to_bytes()[:4], b'RD03')

    def test_wrap_uses_whole_glyphs_and_occlusion_leaves_ranges_alone(self):
        text = dict(x=0, y=0, w=26, h=100, layer=8, buffer_ptr='a')
        buffer = {'a': ',<' * 6}
        before = compile_scene(scene([text], buffers=buffer))
        cover = dict(x=6, y=0, w=10, h=100, layer=9)
        after = compile_scene(scene([text], [cover], buffer))
        self.assertEqual(before.texts, after.texts)
        self.assertEqual(before.codepoints, after.codepoints)
        self.assertEqual([(d['first'], d['end'], d['width'], d['top'])
                          for d in map(unpack_text, before.texts)],
                         [(0, 5, 24, 0), (5, 9, 23, 32), (9, 12, 18, 64)])

    def test_layout_binding_ignores_ink_and_relocation_but_tracks_spacing(self):
        from fpga.font_v2 import load_font
        from tests.python.test_font_v2 import changed_font
        font = load_font()
        text = dict(x=0, y=0, w=26, h=100, layer=8, buffer_ptr='a')
        spec = scene([text], buffers={'a': ',<' * 6})
        before = compile_scene(spec, font)
        self.assertEqual(before, compile_scene(spec, changed_font(font, pattern=0, relocate_words=8)))
        after = compile_scene(spec, changed_font(font, spacing=font.spacing+5))
        self.assertNotEqual(before.font_layout, after.font_layout)
        self.assertNotEqual(before.texts, after.texts)

    def test_text_priority_ranks_follow_layer_then_program_order(self):
        texts = [dict(x=0, y=0, w=40, h=40, layer=n, buffer_ptr=str(i))
                 for i, n in enumerate((8, 2, 8))]
        image = compile_scene(scene(texts, buffers={'0': 'A', '1': 'B', '2': 'C'}))
        self.assertEqual([unpack_text(w)['layer'] for w in image.texts], [2, 8, 8])
        self.assertEqual(image.codepoints, tuple(map(ord, 'BAC')))

    def test_identical_snapshots_share_codepoint_storage(self):
        texts = [dict(x=i*40, y=0, w=40, h=40, layer=8, buffer_ptr=str(i)) for i in range(2)]
        image = compile_scene(scene(texts, buffers={'0': 'AB', '1': 'AB'}))
        self.assertEqual(image.codepoints, (65, 66))
        self.assertEqual(unpack_text(image.texts[0])['first'], unpack_text(image.texts[1])['first'])

    def test_corruption_and_old_scene_magic_are_rejected(self):
        data = bytearray(compile_scene(scene()).to_bytes())
        data[0x100] ^= 1
        with self.assertRaisesRegex(ValueError, 'checksum'):
            decode_scene(data)
        data = bytearray(compile_scene(scene()).to_bytes())
        for old_magic in (b'RY04', b'RD01', b'RD02'):
            data[:4] = old_magic
            with self.assertRaises(ValueError):
                decode_scene(data)

    def test_invalid_unicode_rejected_even_with_a_repaired_checksum(self):
        image = compile_scene(scene([dict(x=0, y=0, w=40, h=40, layer=8, buffer_ptr=0)], buffers={'0': 'A'}))
        data = bytearray(image.to_bytes())
        struct.pack_into('<I', data, CODEPOINTS_OFFSET, 0x110000)
        struct.pack_into('<I', data, 24, (image.font_layout+sum(data[0x100:])) & 0xffffffff)
        with self.assertRaisesRegex(ValueError, 'Unicode'):
            decode_scene(data)

    def test_source_limits_fail_before_export(self):
        rectangles = [dict(x=0, y=0, w=1, h=1, layer=1)]*(MAX_NODES+1)
        with self.assertRaisesRegex(ValueError, '255'):
            compile_scene(scene(shapes=rectangles))

    def test_named_upload_targets_the_new_scene_without_physical_programming(self):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from unittest.mock import patch
        from compiler.backend import program
        with TemporaryDirectory() as directory, patch('compiler.backend.run_programmer',
                return_value=SimpleNamespace(returncode=0, stdout='{"ok":true}', stderr='')) as upload:
            result = program(scene(), directory=directory)
            self.assertTrue(result['ok'])
            self.assertEqual(result['fileName'], 'rounded-scene.bin')
            command = upload.call_args.args[0]
            self.assertEqual(Path(command[1]).name, 'program_assets.py')
            self.assertEqual(command[2], result['path'])
            self.assertEqual(Path(command[3]).name, 'Anana-Regular-v2.bin')
            self.assertEqual(len(command), 4)
