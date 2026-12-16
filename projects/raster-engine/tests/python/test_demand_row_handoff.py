"""Split-clock row publication with the actual Y/X producer."""
import unittest

from tests.python.test_hardware import AVAILABLE, HardwareTests as _Base
from fpga.demand import Program, TextRenderer, execute
from fpga.demand_compile import compile_scene, reference_scene
from fpga.font_v2 import load_font
from tests.python.test_demand_compile import scene

if AVAILABLE:
    import pypeline as p
    from fpga.demand_row_handoff import make_row_writer, schedule_row
    from fpga.pingpong import schedule_timing_t
    from fpga.scene_font import font_config


@unittest.skipUnless(AVAILABLE, 'requires pinned native runtime')
class RowHandoffTests(unittest.TestCase):
    setUp = _Base.setUp

    def timing(self, **changes):
        return p.sim_zero(schedule_timing_t)._replace(**changes)

    def test_cpu_writes_complete_rows_before_scanout_claims(self):
        spec = scene([dict(x=10, y=-13, w=120, h=60, layer=8, buffer_ptr='a')],
                     [dict(x=0, y=0, w=1920, h=1080, layer=2),
                      dict(x=30, y=0, w=20, h=1080, layer=9)], {'a': 'AV ─★'})
        image = compile_scene(spec)
        writer = make_row_writer(image, shared_memory=False)
        font = load_font()
        config = font_config(font)
        reference = Program(spec)
        text_data = a = b = 0
        ram = [None] * 4096
        busy_timing = self.timing()
        completed = success = 0

        def scan(timing=busy_timing, blank=0):
            return p.sim_call(schedule_row, timing, blank, 1, completed, success)

        scan(self.timing(bootstrap=1), blank=1)
        scan(blank=1)
        for wanted in range(3):
            request = scan(blank=wanted == 0).request
            self.assertEqual(request.row, wanted)
            self.assertNotEqual(request.token, completed)
            base = (wanted & 1) << 11
            addresses = []
            # 2,200 * 100/148.5 = 1,481 CPU clocks per line. Leave time
            # for the two synchronized tokens and the scanout input stage.
            for _ in range(1468):
                result = p.sim_call(writer, request.row, request.token, 1,
                    len(image.edges), config, text_data, a, b)
                cp_index = int(result.text_address)
                text_data = image.codepoints[cp_index] if cp_index < len(image.codepoints) else 0
                a = font.payload[int(result.font_address_a)]
                b = font.payload[int(result.font_address_b)]
                self.assertFalse(result.invalid)
                if result.write:
                    address = int(result.address)
                    self.assertEqual(address, base + len(addresses))
                    addresses.append(address)
                    ram[address] = int(result.packet)
                if result.token == request.token:
                    completed, success = int(result.token), int(result.success)
                    break
            else:
                self.fail(f'row {wanted} missed the 100 MHz producer budget')
            self.assertTrue(success)
            claim = scan(self.timing(handoff=1, claim=1, wanted=wanted,
                                     following=wanted+1, start_next=1))
            self.assertTrue(claim.rendering)
            self.assertFalse(claim.deadline)
            actual = bytearray()
            for address in addresses:
                word = ram[address]
                foreground, background = (word >> 8) & 63, (word >> 14) & 63
                count = ((word >> 20) & 7) + 1
                self.assertEqual(bool(word >> 23), address == addresses[-1])
                actual.extend(foreground if word & (1 << x) else background for x in range(count))
            reference.advance(wanted)
            expected = execute(reference.instructions(), TextRenderer(reference.buffers, font))
            self.assertEqual(actual, expected)

    def test_packed_rd03_dense_row_meets_cpu_scanline_budget(self):
        from fpga.demand_font36 import packed_probe_config
        from fpga.demand_font36_image import pack_font
        spec = scene([dict(x=0, y=0, w=1920, h=32, layer=8, buffer_ptr='a')],
                     buffers={'a': ',<' * 400})
        image = compile_scene(spec)
        writer = make_row_writer(image, shared_memory=False, packed=True)
        font = load_font()
        packed = pack_font(font)
        config = packed_probe_config(packed)
        words = packed.words + (0,) * (1024 - len(packed.words))
        text_data = a = b = 0
        packets = []
        p.sim_reset()
        request = 1
        result = None
        for cycle in range(1468):
            result = p.sim_call(writer, 13, request, 1, len(image.edges),
                                config, text_data, a, b)
            cp = int(result.text_address)
            text_data = image.codepoints[cp] if cp < len(image.codepoints) else 0
            # The 36-bit RFV2 RAM retains both read outputs on disabled cycles.
            if result.font_enable:
                a = words[int(result.font_address_a)]
                b = words[int(result.font_address_b)]
            self.assertFalse(result.invalid, f'CPU clock {cycle}')
            if result.write:
                self.assertEqual(int(result.address), len(packets) + 2048)
                packets.append(int(result.packet))
            if result.token == request:
                break
        else:
            self.fail('Dense RD03 row missed 1,468-clock CPU handoff budget')
        self.assertTrue(result.success)
        self.assertLessEqual(cycle, 1467)
        actual = bytearray()
        for n, word in enumerate(packets):
            count = ((word >> 20) & 7) + 1
            foreground, background = (word >> 8) & 63, (word >> 14) & 63
            actual.extend(foreground if word & (1 << bit) else background
                          for bit in range(count))
            self.assertEqual(bool(word & (1 << 23)), n == len(packets) - 1)
        reference = Program(reference_scene(image))
        reference.advance(13)
        expected = execute(reference.instructions(), TextRenderer(reference.buffers, font))
        self.assertEqual(actual, expected)
        print(f'Packed RD03 row writer: {cycle} CPU clocks, {len(packets)} packets', flush=True)

    def test_a_late_row_cannot_reopen_the_failed_frame(self):
        blank = self.timing()
        claim = self.timing(handoff=1, claim=1, wanted=0, following=1, start_next=1)
        p.sim_call(schedule_row, blank, 1, 1, 0, 0)
        request = p.sim_call(schedule_row, blank, 1, 1, 0, 0).request
        self.assertEqual(request.token, 1)
        missed = p.sim_call(schedule_row, claim, 0, 1, 0, 0)
        self.assertTrue(missed.deadline)
        self.assertFalse(missed.rendering)
        late = p.sim_call(schedule_row, claim, 0, 1, 1, 1)
        self.assertFalse(late.rendering)
        p.sim_call(schedule_row, self.timing(bootstrap=1), 1, 1, 1, 1)
        p.sim_call(schedule_row, blank, 1, 1, 1, 1)
        next_frame = p.sim_call(schedule_row, claim, 0, 1, 0, 1)
        self.assertTrue(next_frame.rendering)
