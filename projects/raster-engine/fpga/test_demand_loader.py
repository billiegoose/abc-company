"""RD03 preflight/copy decoder with ordered bytes and input stalls."""
import struct
import unittest

from fpga.test_hardware import AVAILABLE, HardwareTests as _Base
from fpga.test_demand_compile import scene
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

    def consume(self, data, stalls=False):
        p.sim_call(consume_scene_byte, 0, 0, 0, 1, len(data))
        writes = {k: [] for k in ('palette', 'edge', 'text', 'codepoint')}
        pointer = 0
        for cycle in range(len(data)*2+16):
            valid = pointer < len(data) and not (stalls and cycle % 7 == 0)
            value = data[pointer] if valid else 0
            if valid:
                pointer += 1
            out = p.sim_call(consume_scene_byte, value, int(valid), 0, 0, len(data))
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
