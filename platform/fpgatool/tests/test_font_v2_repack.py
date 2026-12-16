"""Exercise the production RFV2 loader and converter sharing one font RAM."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_font_v2_live as live
from hardware.font_v2.format import HEADER_WORDS, CHECKSUM_WORD

p = live.p
image = live.image
if p is not None:
    from hardware.font_v2 import packed_loader
    from hardware.font_v2.repack import repack_result_t
    from hardware.font_v2.packed_renderer import read_packed_glyph_row
    from hardware.live_flash_protocol import RELOAD

    @p.hw_func
    def supply_response(data: p.uint36_t):
        packed_loader.repack_response = data

    @p.hw_func
    def conversion_request() -> repack_result_t:
        return packed_loader.repack_request


def edit_image(payload, replacements):
    words = list(struct.unpack('<1064I', payload))
    for index, value in replacements.items():
        words[index] = value
    words[CHECKSUM_WORD] = 0
    words[CHECKSUM_WORD] = -sum(words) & 0xffffffff
    return struct.pack('<1064I', *words)


def relocate(payload, offset):
    words = list(struct.unpack('<1064I', payload))
    replacements = {4: words[4] + 4*offset}
    replacements.update({i: words[i] + offset for i in range(5, 10)})
    replacements.update({i: words[i] + (offset << 16) for i in (24, 26)})
    shifted = words[:HEADER_WORDS] + [0]*offset + words[HEADER_WORDS:-offset]
    return edit_image(struct.pack('<1064I', *shifted), replacements)


def expected_image(data):
    """Independent decode into glyph rows, mapping and the converted memory."""
    words = struct.unpack('<1064I', data)
    h, source = words[:HEADER_WORDS], words[HEADER_WORDS:]
    metadata, crops, rows, _, patterns = h[5:10]
    geometry = []
    decoded = []
    result = list(source)
    for index in range(h[10]):
        d = source[metadata + index]
        crop_id = (d >> 11) & 31
        c = (source[crops + crop_id // 2] >> (16 * (crop_id % 2))) & 4095
        geometry.append(c)
        top, height, mirror = c & 31, (c >> 5) & 63, c >> 11
        ink = [0] * 32
        for y in range(height):
            offset = d & 2047
            offset += min(y, height-1-y) if mirror else y
            row_id = (source[rows + offset // 4] >> (8 * (offset % 4))) & 255
            ink[top+y] = source[patterns + (d >> 31)*256 + row_id] & 0x1fffff
        decoded.append(tuple(ink))
        result[metadata + index] = (d & 2047) | ((d >> 16) << 11) | ((c & 511) << 27)
    mapping = {}
    for a, b in zip(h[24:28:2], h[25:28:2]):
        prefix, base, overlaid = a & 65535, (a >> 16) & 1023, bool(a & (1 << 26))
        first, count = b & 255, b >> 8
        for low in range(256):
            addr = base + (low if overlaid else low // 4)
            shift = 21 if overlaid else 8 * (low % 4)
            original = (source[addr] >> shift) & 255
            glyph = first + original if original < count else 0
            mapping[(prefix << 8) | low] = glyph
            high = geometry[glyph] >> 9
            if overlaid:
                result[addr] = (result[addr] & 0x1fffff) | (glyph << 21) | (high << 29)
            else:
                entry = (original if glyph else 15) | (high << 4)
                result[addr] = (result[addr] & ~(255 << shift)) | (entry << shift)
    return h, source, result, mapping, decoded


@unittest.skipIf(p is None, 'requires Pypeline')
class PackedReloadTests(unittest.TestCase):
    # Reuse the file/flash model, mailbox commands, and event loop. Keep the
    # old tests attached to the ordinary loader.
    make_loader = staticmethod(lambda: packed_loader.make_packed_loader())
    tick = live.LiveReloadTests.tick
    until = live.LiveReloadTests.until
    begin = live.LiveReloadTests.begin

    def setUp(self):
        self.memory = [0] * 1024
        self.response = 0
        self.converted = []
        self.config = None
        live.LiveReloadTests.setUp(self)

    def load(self, start, deadline):
        p.sim_call(supply_response, self.response)
        boot = live.LiveReloadTests.load(self, start, deadline)
        req = p.sim_call(conversion_request)
        if req.read_enable:
            self.assertFalse(boot.font.ready or boot.font.write_enable)
            self.response = self.memory[int(req.read_address)]
        if req.write_enable:
            self.assertFalse(boot.font.ready or boot.font.write_enable)
            self.assertFalse(req.read_enable)
            address, value = int(req.write_address), int(req.write_data)
            self.memory[address] = value
            self.converted.append(address)
        if boot.font.write_enable:
            self.memory[int(boot.font.write_address)] = int(boot.font.write_data)
        if boot.font.ready:
            self.config = p.sim_call(packed_loader.packed_config, boot.font)
        return boot

    def boot(self):
        out = self.until(lambda o: o.font.ready and not o.busy)
        self.assertEqual(len(self.writes), 1024)
        self.assertEqual(out.generation, 1)
        self.assertEqual(self.memory, expected_image(self.data)[2])
        self.writes.clear()
        self.converted.clear()

    def wait_for_blank(self):
        self.until(lambda o: self.starts == 3)
        for _ in range(4300):
            out = self.tick()
            self.assertTrue(out.font.ready)
            self.assertFalse(self.converted or self.writes)
        self.tick(start=1)

    def check_glyphs(self, data, y):
        h, source, _, mapping, rows = expected_image(data)
        chars = list(map(ord, 'AVATAR ,<')) + [0x2500, 0x25ff, 0x1f600, 10, 65]
        a = b = text = 0
        history = []
        for cycle in range(120):
            out = p.sim_call(read_packed_glyph_row, self.config, text, a, b,
                             y, 0, len(chars), 5, int(cycle == 0), 0, 1, 0)
            index = int(out.text_address)
            text = chars[index] if index < len(chars) else 0
            if out.enable:
                a = self.memory[int(out.font_address_a)]
                b = self.memory[int(out.font_address_b)]
            if not out.valid:
                continue
            row = out.row
            n = len(history)
            self.assertEqual(row.index, n)
            self.assertEqual(row.after, n+1)
            if chars[n] == 10:
                self.assertEqual(row.kind, 1)
                return
            self.assertEqual(row.kind, 0)
            glyph = mapping.get(chars[n], 0)
            desc = source[h[5]+glyph]
            origin = 5
            if history:
                candidates = []
                for old, pos in history[-2:]:
                    pair = (((old >> 16) & 31) << 5) | ((desc >> 21) & 31)
                    kern = (source[h[8] + pair//8] >> (4*(pair%8))) & 15
                    candidates.append(pos + ((old >> 26) & 31) + h[14] - kern)
                origin = max(candidates)
            self.assertEqual((int(row.bits), int(row.width), int(row.origin)),
                             (rows[glyph][y], (desc >> 26) & 31, origin))
            history.append((desc, origin))
        self.fail('Packed reader did not return the newline')

    def test_boot_and_reload_repack_before_ready(self):
        self.boot()
        self.check_glyphs(self.data, 13)
        self.begin()
        self.data = relocate(image(9), 8)
        self.tick(command=RELOAD)
        self.wait_for_blank()
        mark = self.until(lambda o: bool(self.converted))
        self.assertFalse(mark.font.ready)
        self.assertEqual(mark.generation, 1)
        ready = self.until(lambda o: o.font.ready and not o.busy)
        self.assertEqual(ready.generation, 2)
        self.assertEqual(self.memory, expected_image(self.data)[2])
        self.check_glyphs(self.data, 13)

    def test_unsupported_preflight_preserves_live_font(self):
        self.boot()
        old_memory = self.memory.copy()
        self.begin()
        self.data = edit_image(self.data, {26: struct.unpack_from('<I', self.data, 104)[0] ^ 1})
        self.tick(command=RELOAD)
        out = self.until(lambda o: o.font.error and not o.busy)
        self.assertTrue(out.font.ready)
        self.assertEqual(out.generation, 1)
        self.assertFalse(self.writes or self.converted)
        self.assertEqual(self.memory, old_memory)

    def test_conversion_deadline_blocks_publication_until_retry(self):
        self.boot()
        self.begin()
        self.data = image(9)
        self.tick(command=RELOAD)
        self.wait_for_blank()
        self.until(lambda o: bool(self.converted))
        self.tick(deadline=1)
        out = self.until(lambda o: o.font.error and not o.busy)
        self.assertFalse(out.font.ready)
        self.assertEqual(out.generation, 1)
        count = len(self.converted)
        for _ in range(5):
            self.assertFalse(self.tick().font.ready)
        self.assertEqual(len(self.converted), count)
        self.begin(ready=False)
        self.tick(command=RELOAD)
        out = self.until(lambda o: o.font.ready and not o.busy)
        self.assertEqual(out.generation, 2)
        self.assertEqual(self.memory, expected_image(self.data)[2])
