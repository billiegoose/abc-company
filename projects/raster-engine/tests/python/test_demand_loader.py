"""RD03 preflight/copy decoder with ordered bytes and input stalls."""
import struct
import unittest

from tests.python.test_hardware import AVAILABLE, HardwareTests as _Base
from tests.python.test_demand_compile import scene
from fpga.demand_compile import compile_scene, CODEPOINTS_OFFSET

if AVAILABLE:
    import pypeline as p
    from fpga.demand_loader import consume_scene_byte


class DemandLoaderHardwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not AVAILABLE:
            raise unittest.SkipTest('requires pinned native runtime')

    def setUp(self):
        _Base.setUp(self)

    def image(self):
        return compile_scene(scene([dict(x=-7, y=-3, w=300, h=100, layer=8, buffer_ptr='a')],
                                   [dict(x=10, y=5, w=90, h=90, layer=3)], {'a': 'A─😀'}))

    def consume(self, data, stalls=False, rounded=False, rdc2=False):
        p.sim_call(consume_scene_byte, 0, 0, 0, 1, len(data), int(rounded), int(rdc2))
        writes = {k: [] for k in ('palette', 'edge', 'text', 'codepoint', 'curve')}
        pointer = 0
        for cycle in range(len(data)*2+16):
            valid = pointer < len(data) and not (stalls and cycle % 7 == 0)
            value = data[pointer] if valid else 0
            if valid:
                pointer += 1
            out = p.sim_call(consume_scene_byte, value, int(valid), 0, 0, len(data), int(rounded), int(rdc2))
            for k in writes:
                if getattr(out, k+'_write'):
                    writes[k].append((int(out.index), int(out.data)))
            if out.ready or out.error:
                return out, writes
        self.fail('RD03 parser did not finish')

    def test_all_source_memories_and_unicode_survive_stalled_byte_delivery(self):
        image = self.image()
        out, writes = self.consume(image.to_bytes(), stalls=True)
        self.assertFalse(out.error)
        self.assertTrue(out.ready)
        self.assertEqual(out.edge_count, len(image.edges))
        self.assertEqual(out.text_count, len(image.texts))
        self.assertEqual(out.codepoint_count, len(image.codepoints))
        self.assertEqual(out.font_layout, image.font_layout)
        self.assertEqual(writes['palette'], list(enumerate(image.palette)))
        self.assertEqual(writes['edge'], list(enumerate(image.edges+(0,)*(512-len(image.edges)))))
        self.assertEqual(writes['text'], list(enumerate(image.texts+(0,)*(64-len(image.texts)))))
        self.assertEqual(writes['codepoint'], list(enumerate(image.codepoints)))

    def test_checksum_header_and_unicode_fail_preflight(self):
        original = self.image().to_bytes()
        variants = []
        data = bytearray(original)
        data[:4] = b'RY04'
        variants.append(data)
        data = bytearray(original)
        data[:4] = b'RD01'
        variants.append(data)
        data = bytearray(original)
        data[-1] ^= 1
        variants.append(data)
        data = bytearray(original)
        struct.pack_into('<I', data, CODEPOINTS_OFFSET, 0x110000)
        struct.pack_into('<I', data, 24, (struct.unpack_from('<I', data, 32)[0]+sum(data[0x100:])) & 0xffffffff)
        variants.append(data)
        data = bytearray(original)
        struct.pack_into('<I', data, 28, len(data)+4)
        variants.append(data)
        for data in variants:
            p.sim_reset()
            out, _ = self.consume(data)
            self.assertTrue(out.error)
            self.assertFalse(out.ready)

    def test_io_failure_clears_write_qualification_and_reset_recovers(self):
        length = len(self.image().to_bytes())
        out = p.sim_call(consume_scene_byte, 0, 0, 1, 0, length)
        self.assertTrue(out.error)
        self.assertFalse(out.ready or out.edge_write or out.text_write or out.codepoint_write)
        out, _ = self.consume(self.image().to_bytes())
        self.assertTrue(out.ready)

    def test_rounded_file_decodes_precomputed_curves_and_rejects_legacy_magic(self):
        from fpga.rounded_format import compile_rounded_scene
        source = scene([dict(x=10,y=10,w=256,h=32,layer=5,buffer_ptr='a')],
                       [dict(x=40,y=40,w=40,h=32,layer=3,radius=[8,4,2,0])], {'a':'A─'})
        image = compile_rounded_scene(source)
        data = image.to_bytes()
        out, writes = self.consume(data, stalls=True, rounded=True)
        self.assertTrue(out.ready)
        self.assertFalse(out.error)
        self.assertEqual(out.edge_count, len(image.entrants))
        self.assertEqual(writes['curve'], list(enumerate(image.deltas + (0,)*(1024-len(image.deltas)))))
        self.assertEqual(writes['edge'][:len(image.entrants)], list(enumerate(image.entrants)))
        self.assertEqual(writes['codepoint'], list(enumerate(image.codepoints)))
        p.sim_reset()
        out, _ = self.consume(data)
        self.assertTrue(out.error)
        self.assertFalse(out.ready)

    def rdc2_image(self):
        from dataclasses import replace
        from fpga.rounded_format import compile_rounded_scene
        source = scene([dict(x=10,y=10,w=256,h=32,layer=5,buffer_ptr='a')],
                       [dict(x=40,y=50,w=300,h=300,layer=3,radius=42)], {'a':'A─😀'})
        image = compile_rounded_scene(source, version=2)
        # Exercise the high data bit and final address in an unused profile.
        words = image.deltas + (0,)*(4095-len(image.deltas)) + (8,)
        return replace(image, deltas=words)

    def test_rdc2_full_curve_and_unicode_sections(self):
        image = self.rdc2_image()
        out, writes = self.consume(image.to_bytes(), stalls=True, rounded=True, rdc2=True)
        self.assertTrue(out.ready)
        self.assertFalse(out.error)
        self.assertEqual(writes['curve'], list(enumerate(image.deltas)))
        self.assertEqual(writes['palette'], list(enumerate(image.palette)))
        self.assertEqual(writes['edge'], list(enumerate(image.entrants+(0,)*(512-len(image.entrants)))))
        self.assertEqual(writes['text'], list(enumerate(image.texts+(0,)*(64-len(image.texts)))))
        self.assertEqual(writes['codepoint'], list(enumerate(image.codepoints)))
        self.assertEqual(int(out.font_layout), image.font_layout)

    def test_rdc2_maximum_file_length(self):
        from dataclasses import replace
        from fpga.rounded_format import RDC2_MAX_LENGTH
        image = self.rdc2_image()
        image = replace(image, codepoints=image.codepoints+(65,)*(4095-len(image.codepoints)))
        data = image.to_bytes()
        self.assertEqual(len(data), RDC2_MAX_LENGTH)
        out, writes = self.consume(data, rounded=True, rdc2=True)
        self.assertTrue(out.ready)
        self.assertFalse(out.error)
        self.assertEqual(writes['codepoint'], list(enumerate(image.codepoints)))
        self.assertEqual(int(out.codepoint_count),4095)

    def test_rdc2_rejects_invalid_curves_with_valid_checksum(self):
        from fpga.rounded_format import CURVES_OFFSET
        original = self.rdc2_image().to_bytes()
        for index, value in ((255,1),(256,9),(4095,255)):
            with self.subTest(index=index,value=value):
                p.sim_reset()
                data = bytearray(original)
                data[CURVES_OFFSET+index] = value
                ne,nt,nc = struct.unpack_from('<3I',data,12)
                layout = struct.unpack_from('<I',data,32)[0]
                struct.pack_into('<I',data,24,(layout+ne+nt+nc+sum(data[256:])) & 0xffffffff)
                out, _ = self.consume(data, rounded=True, rdc2=True)
                self.assertTrue(out.error)
                self.assertFalse(out.ready)

    def test_rdc2_rejects_wrong_format_mode(self):
        data = self.rdc2_image().to_bytes()
        for rounded, rdc2 in ((True,False),(False,True),(False,False)):
            with self.subTest(rounded=rounded,rdc2=rdc2):
                p.sim_reset()
                out, _ = self.consume(data,rounded=rounded,rdc2=rdc2)
                self.assertTrue(out.error)
                self.assertFalse(out.ready)
        p.sim_reset()
        from fpga.rounded_format import compile_rounded_scene
        old = compile_rounded_scene(scene([], [dict(x=10,y=10,w=40,h=40,layer=3,radius=8)], {}))
        out, _ = self.consume(old.to_bytes(), rounded=True, rdc2=True)
        self.assertTrue(out.error)
        self.assertFalse(out.ready)
