import struct
import unittest

from fpga.demand_compile import (compile_scene, decode_scene, unpack_text,
                                 CODEPOINTS_OFFSET, MAX_NODES)


def scene(texts=(), shapes=(), buffers=None):
    return dict(width=1920, height=1080, palette=['#000000']+['#ffffff']*63,
                texts=list(texts), shapes=list(shapes), textBuffers=buffers or {})


class DemandCompileTests(unittest.TestCase):
    def test_roundtrip_contains_raw_unicode_and_text_descriptors_not_glyphs(self):
        text = dict(x=-3, y=-2, w=300, h=80, layer=8, buffer_ptr='a')
        image = compile_scene(scene([text], buffers={'a': 'AV─😀\nB'}))
        self.assertEqual(decode_scene(image.to_bytes()), image)
        self.assertEqual(image.codepoints, tuple(map(ord, 'AV─😀\nB')))
        self.assertEqual(len(image.edges), 2)
        self.assertEqual(unpack_text(image.texts[0]),
                         dict(first=0, end=6, left=-3, top=-2, width=300, layer=8))
        self.assertEqual(image.to_bytes()[:4], b'RD02')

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
        for old_magic in (b'RY04', b'RD01'):
            data[:4] = old_magic
            with self.assertRaises(ValueError):
                decode_scene(data)

    def test_invalid_unicode_rejected_even_with_a_repaired_checksum(self):
        image = compile_scene(scene([dict(x=0, y=0, w=40, h=40, layer=8, buffer_ptr=0)], buffers={'0': 'A'}))
        data = bytearray(image.to_bytes())
        struct.pack_into('<I', data, CODEPOINTS_OFFSET, 0x110000)
        struct.pack_into('<I', data, 24, sum(data[0x100:]) & 0xffffffff)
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
        from fpga.backend import program
        with TemporaryDirectory() as directory, patch('fpga.backend.run_programmer',
                return_value=SimpleNamespace(returncode=0, stdout='', stderr='')) as upload:
            result = program(scene(), directory=directory, engine='demand')
            self.assertTrue(result['ok'])
            self.assertEqual(result['fileName'], 'demand-scene.bin')
            command = upload.call_args.args[0]
            self.assertEqual(command[1], 'program-file')
            self.assertEqual(command[command.index('--name')+1], 'demand-scene.bin')
            self.assertEqual(command[command.index('--type')+1], 'scene')
