"""Real scheduler handoff and packet-buffer scanout with shared raw-text X."""
import unittest

from tests.python.test_hardware import AVAILABLE, HardwareTests as _Base
from fpga.demand import Program, TextRenderer, execute
from fpga.demand_compile import compile_scene, reference_scene
from fpga.font_v2 import load_font
from tests.python.test_demand_compile import scene

if AVAILABLE:
    import pypeline as p
    from fpga.demand_engine import make_demand_engine
    from fpga.demand_y import y_upload_t
    from fpga.loader import load_t
    from fpga.demand_engine import demand_font_t
    from fpga.demand_font36 import packed_probe_config
    from fpga.demand_font36_image import pack_font
    from vga.types import vga_pos_t, vga_timing_signals_t


class DemandEngineHardwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not AVAILABLE:
            raise unittest.SkipTest('requires pinned native runtime')

    def setUp(self):
        _Base.setUp(self)

    def test_y_x_packet_commit_and_two_scanline_handoffs(self):
        spec = scene([dict(x=10, y=-13, w=120, h=60, layer=8, buffer_ptr='a')],
                     [dict(x=0, y=0, w=1920, h=1080, layer=2),
                      dict(x=30, y=0, w=20, h=1080, layer=9)], {'a': 'AV ─★'})
        image = compile_scene(spec)
        font = load_font()
        engine = make_demand_engine(image, packed=True)
        upload = p.sim_zero(y_upload_t)
        palette = p.sim_zero(load_t)
        packed = pack_font(font)
        words = packed.words + (0,) * (1024-len(packed.words))
        loaded = demand_font_t(config=packed_probe_config(packed), ready=1)
        data = a = b = 0
        actual = []
        def tick(x, y):
            nonlocal data, a, b
            sig = vga_timing_signals_t(pos=vga_pos_t(x=x, y=y),
                active=int(x < 1920 and y < 1080), hsync=0, vsync=0,
                start_of_frame=int(x == 0 and y == 0), end_of_frame=0)
            out = p.sim_call(engine, sig, 1, len(image.edges), upload, palette,
                             loaded, data, a, b)
            address = int(out.text_address)
            data = image.codepoints[address] if address < len(image.codepoints) else 0
            if out.font_enable:
                a = words[int(out.font_address_a)]
                b = words[int(out.font_address_b)]
            self.assertFalse(out.deadline, f'({x}, {y}) deadline')
            self.assertFalse(out.invalid, f'({x}, {y}) invalid')
            self.assertFalse(out.scanout.underrun, f'({x}, {y}) underrun')
            if out.scanout.active:
                actual.append(int(out.scanout.layer))
        for x in range(2200):
            tick(x, 1080)
        for x in range(1900, 2200):
            tick(x, 1124)
        for y in range(2):
            for x in range(2200):
                tick(x, y)
        program = Program(reference_scene(image))
        expected = bytearray()
        for y in range(2):
            program.advance(y)
            expected.extend(execute(program.instructions(), TextRenderer(program.buffers, font)))
        self.assertEqual(bytearray(actual), expected)
        # Interrupt an active row with a font reload, then restart in vblank.
        # Packets queued across either new boundary must not acquire the next
        # job's row/epoch or leak into its first scanline.
        for x in range(100):
            tick(x, 2)
        loaded = loaded._replace(ready=0)
        for x in range(100, 116):
            tick(x, 2)
        for x in range(8):
            tick(x, 1080)
        loaded = loaded._replace(ready=1)
        for x in range(8, 2200):
            tick(x, 1080)
        for x in range(1900, 2200):
            tick(x, 1124)
        actual.clear()
        for y in range(2):
            for x in range(2200):
                tick(x, y)
        self.assertEqual(bytearray(actual), expected)
