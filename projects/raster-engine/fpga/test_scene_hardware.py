import unittest
from dataclasses import replace
from fpga.test_hardware import AVAILABLE, HardwareTests as _HardwareTests

if AVAILABLE:
    from pypeline import sim_call, sim_zero
    from fpga.scene_y import make_scene_y
    from fpga.scene_loader import load_scene, assets_t
    from fpga.scene_compile import Primitive, SceneProgram, decode_scene, font_row
    from fpga.pingpong import y_job_t
    from fpga.format import WIDTH
    from fpga.font_v2 import SCENE_FLASH_BASE as FLASH_BASE, load_font
    from fpga.scene_font import font_config
    from hardware.font_v2.loader import font_v2_load_t
    from fpga.test_font_v2 import changed_font


@unittest.skipUnless(AVAILABLE, 'Requires Pypeline runtime on PYTHONPATH')
class SceneHardwareTests(unittest.TestCase):
    def setUp(self):
        _HardwareTests.setUp(self)
        self.image = load_font()
        self.font = sim_zero(font_v2_load_t)._replace(ready=1, config=font_config(self.image))

    def fixture(self):
        primitives = (Primitive(0, 3, 0, WIDTH, 2, True),
                      Primitive(0, 3, 3, 24, 8, False, 0, 0, 1),
                      Primitive(1, 2, 10, 20, 9, True),
                      Primitive(2, 3, WIDTH-1, WIDTH, 7, True))
        events = tuple(enumerate(primitives))
        rows = (0, 2, 3, 4)+(4,)*1077
        return SceneProgram(tuple(range(64)), primitives, tuple(enumerate(primitives)), rows, self.image, 4, {})

    def test_y_generates_rect_text_overlap_and_advances_glyph_rows(self):
        program = self.fixture()
        producer = make_scene_y(decode_scene(program.to_bytes(), program.font))
        assets = sim_zero(assets_t)._replace(ready=1, event_count=4)
        for row in range(4):
            sim_call(producer, y_job_t(start=1, cancel=1, row=row, epoch=1), assets, self.font)
            words = []
            for cycle in range(3000 if row == 0 else 2200):
                output = sim_call(producer, y_job_t(start=0, cancel=0, row=0, epoch=0), assets, self.font)
                self.assertFalse(output.error, (row, cycle, output))
                if output.valid:
                    self.assertEqual((int(output.row), int(output.epoch)), (row, 1))
                    words.append((int(output.end_x), int(output.layer)))
                    if output.end_x == WIDTH:
                        break
            else:
                self.fail(f'Y row {row} missed its 2,200-cycle deadline')
            pixels, x = [], 0
            for endpoint, layer in words:
                self.assertGreater(endpoint, x)
                pixels.extend([layer]*(endpoint-x))
                x = endpoint
            expected = []
            for x in range(WIDTH):
                layer = 2 if row < 3 else 0
                if row < 3 and 3 <= x < 24 and (font_row(program.font, row) >> (x-3+1)) & 1:
                    layer = 8
                if row == 1 and 10 <= x < 20:
                    layer = 9
                if row == 2 and x == WIDTH-1:
                    layer = 7
                expected.append(layer)
            self.assertEqual(pixels, expected, f'row {row}, {words}')

    def load(self, data):
        pending, writes = None, dict(palette=[], row=[], event=[], font=[])
        for cycle in range(len(data)*3):
            done = pending is not None
            byte = data[pending-FLASH_BASE] if done else 0
            pending = None
            out = sim_call(load_scene, int(not done), int(done), byte, 0)
            if out.request:
                pending = int(out.address)
            for kind in writes:
                if getattr(out, kind+'_write'):
                    writes[kind].append((int(out.index), int(out.part), int(out.data)))
            if out.ready or out.error:
                return out, writes
        self.fail('Scene loader did not finish')

    def test_loader_populates_all_asset_memories_and_rejects_checksum_errors(self):
        program = self.fixture()
        data = program.to_bytes()
        result, writes = self.load(data)
        self.assertTrue(result.ready)
        self.assertFalse(result.error)
        self.assertEqual([v for _, _, v in writes['palette']], list(program.palette))
        self.assertEqual([v for _, _, v in writes['row']], list(program.rows))
        self.assertEqual(len(writes['event']), 40)
        self.assertEqual(writes['font'], [])
        sim_call(load_scene, 1, 0, 0, 1)
        broken = bytearray(data)
        broken[0x1000] ^= 1
        result, _ = self.load(broken)
        self.assertTrue(result.error)
        self.assertFalse(result.ready)

    def test_byte_banks_preserve_high_event_addresses_and_row_pointer_bits(self):
        from fpga.scene_memory import make_scene_memory
        memory = make_scene_memory()
        idle = sim_zero(assets_t)
        def tick(load=idle, row=0, row_read=0, event=0, event_read=0):
            return sim_call(memory, load, row, row_read, event, event_read, 0, 0, self.font)
        tick(idle._replace(row_write=1, index=1080, data=4096))
        event = int.from_bytes(bytes(range(10)), 'little')
        for part in range(10):
            tick(idle._replace(event_write=1, index=4095, part=part, data=(event >> (part*8)) & 255))
        tick(row=1080, row_read=1, event=4095, event_read=1)
        out = tick()
        self.assertTrue(out.row_valid and out.event_valid)
        self.assertEqual((int(out.row_address), int(out.row), int(out.event)), (1080,4096,event))

    def test_invalid_geometry_and_glyph_range_fault_during_setup(self):
        from fpga.scene_compile import pack_event
        # Bypass the host validator deliberately to exercise the hardware guard.
        for primitive in (Primitive(0, 2, 0, WIDTH+1, 2, True),
                          Primitive(1, 2, 0, 10, 2, True),
                          Primitive(0, 33, 0, 21, 2, False, 2)):
            producer = make_scene_y(((0,)*64, (0,)+(1,)*1080,
                                     (pack_event(0, primitive),), self.image))
            assets = sim_zero(assets_t)._replace(ready=1, event_count=1)
            sim_call(producer, y_job_t(start=1, cancel=1, row=0, epoch=1), assets, self.font)
            for cycle in range(160):
                out = sim_call(producer, sim_zero(y_job_t), assets, self.font)
                self.assertFalse(out.valid)
                if out.error:
                    break
            else:
                self.fail('Malformed event was not rejected during row setup')
            out = sim_call(producer, y_job_t(start=0, cancel=1, row=0, epoch=1), assets, self.font)
            self.assertFalse(out.error)
            for _ in range(4):
                self.assertFalse(sim_call(producer, sim_zero(y_job_t), assets, self.font).error)

    def test_all_64_lanes_can_be_replaced_at_a_row_boundary(self):
        # Replace every full-width rectangle with a striped glyph on row 1.
        # This combines maximum setup work with over 1,400 emitted X runs,
        # including a color change on the final pixel of the scanline.
        rectangles = tuple(Primitive(0, 1, 0, WIDTH, 1+i % 63, True) for i in range(64))
        glyphs = tuple(Primitive(1, 2, i*30 if i < 63 else WIDTH-21,
                                 i*30+21 if i < 63 else WIDTH,
                                 8, False, 0, 1) for i in range(64))
        primitives = rectangles+glyphs
        events = tuple(enumerate(rectangles))+tuple(enumerate(glyphs))
        program = SceneProgram(tuple(range(64)), primitives, events,
                               (0, 64)+(128,)*1079, (0x155555,)+(0,)*31, 64, {})
        font = changed_font(self.image, pattern=0x155555, width=21)
        glyphs = tuple(replace(p, glyph_y=-1) for p in glyphs)
        primitives = rectangles+glyphs
        program = replace(program, primitives=primitives, events=tuple(enumerate(rectangles))+
                          tuple(reversed(tuple(enumerate(glyphs)))), font=font)
        producer = make_scene_y(decode_scene(program.to_bytes(), program.font))
        assets = sim_zero(assets_t)._replace(ready=1, event_count=128)
        for row in range(2):
            sim_call(producer, y_job_t(start=1, cancel=1, row=row, epoch=2), assets, self.font)
            actual = []
            # Row zero is built during vertical blank; later rows get 2200 clocks.
            for cycle in range(3000 if row == 0 else 2200):
                out = sim_call(producer, y_job_t(start=0, cancel=0, row=0, epoch=0), assets, self.font)
                self.assertFalse(out.error)
                if out.valid:
                    actual.append((int(out.end_x), int(out.layer)))
                    if out.end_x == WIDTH:
                        break
            else:
                self.fail('64-event Y program missed its deadline')
            if row == 0:
                self.assertEqual(actual, [(WIDTH, 63)])
            else:
                self.assertGreater(len(actual), 1400)
                self.assertEqual(actual[-2:], [(WIDTH-1, 0), (WIDTH, 8)])
                pixels, previous = [], 0
                for endpoint, layer in actual:
                    self.assertGreater(endpoint, previous)
                    pixels.extend([layer]*(endpoint-previous))
                    previous = endpoint
                expected = [0]*WIDTH
                for glyph in glyphs:
                    for x in range(glyph.left, glyph.right):
                        expected[x] = 8 if (x-glyph.left) % 2 == 0 else 0
                self.assertEqual(pixels, expected)

    def test_font_ready_edge_restarts_row_zero_inside_vertical_blank(self):
        from fpga.scene_dynamic import make_scene_engine
        from vga.types import vga_pos_t, vga_timing_signals_t
        program = SceneProgram((0,)*64, (), (), (0,)*1081, self.image, 1, {})
        engine = make_scene_engine(decode_scene(program.to_bytes(), self.image))
        assets = sim_zero(assets_t)._replace(ready=1)
        def tick(x, y, font):
            sig = sim_zero(vga_timing_signals_t)._replace(pos=vga_pos_t(x=x,y=y))
            return sim_call(engine, sig, assets, 1, font)
        for x in range(4):
            tick(x, 1080, self.font)
        for x in range(4, 8):
            out = tick(x, 1080, self.font._replace(ready=0))
        self.assertTrue(out.job.cancel)
        starts = []
        for x in range(10):
            out = tick(x, 1120, self.font)
            if out.job.start:
                starts.append(int(out.job.row))
            self.assertFalse(out.deadline or out.invalid)
        self.assertEqual(starts, [0])

    def test_live_service_waits_for_paused_clients_and_registered_idle_pins(self):
        from fpga.scene_live import observe_quiescent, register_status, parked_flash
        from hardware.live_flash import live_flash_control, live_flash_application_t
        from hardware.live_flash_protocol import BEGIN, RELEASE
        from hardware.QSPI import qspi_flash_byte_io_t
        pins = sim_zero(qspi_flash_byte_io_t)._replace(cs_n=1)
        pause = 0
        def tick(command=0, *, idle=1, cs=1, clock=0, busy=0, starting=0):
            nonlocal pause
            ack = sim_call(observe_quiescent, pins._replace(cs_n=cs, cclk=clock), idle, pause)
            application = sim_call(register_status,
                live_flash_application_t(ready=1, busy=busy, quiescent=ack, done=0, error=0), starting)
            status = sim_call(live_flash_control, command, application)
            pause = int(status.pause)
            return status
        self.assertEqual(int(sim_call(parked_flash).cs_n), 1)
        self.assertTrue(tick().busy)  # boot starts busy
        self.assertFalse(tick(BEGIN).granted)
        # Neither an active client nor active physical pins may acknowledge.
        for _ in range(3):
            self.assertFalse(tick(idle=0, cs=0, clock=1).granted)
        for _ in range(3):
            self.assertFalse(tick(cs=0, clock=1).granted)
        self.assertFalse(tick().granted)  # capture idle
        self.assertFalse(tick().granted)  # commit grant
        self.assertTrue(tick().granted)
        self.assertTrue(tick(RELEASE).granted)
        self.assertFalse(tick().granted)
        # A local reload and BEGIN on the same cycle must not enter WAIT.
        raced = tick(BEGIN, busy=1, starting=1)
        self.assertTrue(raced.busy)
        self.assertFalse(raced.pause)
        self.assertFalse(tick(busy=1).pause)

    def test_registered_live_status_preserves_reload_completion_and_errors(self):
        from fpga.scene_live import register_status
        from hardware.live_flash import live_flash_control, live_flash_application_t
        from hardware.live_flash_protocol import BEGIN, RELOAD
        raw = sim_zero(live_flash_application_t)._replace(ready=1, quiescent=1)
        def tick(command=0, **changes):
            application = sim_call(register_status, raw._replace(**changes), 0)
            return sim_call(live_flash_control, command, application)
        tick()
        tick(BEGIN)
        tick()
        self.assertTrue(tick().granted)
        self.assertTrue(tick(RELOAD).reload)
        self.assertTrue(tick(busy=1).busy)
        tick(ready=0, busy=1)
        self.assertFalse(int(tick(ready=0, busy=1).status) & 1)
        tick(ready=1, done=1)
        tick()
        success = tick()
        self.assertEqual(int(success.generation), 1)
        self.assertFalse(success.busy)
        self.assertEqual(int(success.status) & 15, 1)
        tick(BEGIN)
        tick()
        self.assertTrue(tick().granted)
        tick(RELOAD)
        tick(error=1)
        tick(error=1)
        failure = tick(error=1)
        self.assertEqual(int(failure.generation), 1)
        self.assertFalse(failure.busy)
        self.assertEqual(int(failure.status) & 15, 9)  # old font READY plus ERROR

    def test_scene_uart_packet_decodes_from_the_serial_bits(self):
        from pypeline import hw_func
        import hardware.uart as uart
        from fpga.scene_diagnostics import report_scene
        from fpga.scene_dynamic import scene_output_t
        from fpga.debug import scene_packets
        for name, value in (('BAUD_DIV', 4), ('HALF_BAUD_DIV', 2)):
            self.addCleanup(setattr, uart, name, getattr(uart, name))
            setattr(uart, name, value)
        self.addCleanup(setattr, uart, 'uart_echo', uart.uart_echo)
        uart.uart_echo = hw_func(uart.uart_echo.__wrapped__)
        assets = sim_zero(assets_t)._replace(ready=1, event_count=443, font_count=1440)
        state = sim_zero(scene_output_t)._replace(ready=1, deadline=1)
        previous, start, bit, value = 1, None, 0, 0
        received = bytearray()
        for cycle in range(2500):
            tx = int(sim_call(report_scene, assets, state))
            if start is None and previous == 1 and tx == 0:
                start, bit, value = cycle, 0, 0
            if start is not None and cycle == start+6+bit*4:
                if bit < 8:
                    value |= tx << bit
                    bit += 1
                else:
                    self.assertEqual(tx, 1)
                    received.append(value)
                    start = None
            previous = tx
            if len(received) == 32:
                break
        decoded = list(scene_packets(b'noise'+received))
        self.assertEqual(len(decoded), 1)
        self.assertTrue(decoded[0]['ready'] and decoded[0]['deadline'])
        self.assertFalse(decoded[0]['load_error'] or decoded[0]['producer_error'] or decoded[0]['scanout_fault'])
        self.assertEqual((decoded[0]['event_count'], decoded[0]['font_count']), (443, 1440))
        self.assertEqual(decoded[0]['write_checksum'], 0)

    def test_header_capacity_boundaries_and_empty_program(self):
        import struct
        from fpga.scene_compile import MAGIC
        for event_count, font_count, lanes, accepted in [
            (4096, 0, 64, True), (0, 0, 1, True), (4095, 0, 63, True),
            (4097, 0, 1, False), (8192, 0, 1, False), (0, 2049, 1, False),
            (0, 16384, 1, False), (0, 0, 65, False), (0, 0, 0, False),
        ]:
            with self.subTest(events=event_count, font=font_count, lanes=lanes):
                sim_call(load_scene, 1, 0, 0, 1)
                header = struct.pack('<8I', MAGIC, 1920 | (1080 << 16), event_count, font_count, 0, lanes, 0, 0)
                pending, passed = None, False
                for _ in range(100):
                    done = pending is not None
                    byte = header[pending-FLASH_BASE] if done else 0
                    pending = None
                    out = sim_call(load_scene, int(not done), int(done), byte, 0)
                    if out.error:
                        break
                    if out.request:
                        if out.address >= FLASH_BASE+0x100:
                            passed = True
                            break
                        pending = int(out.address)
                self.assertEqual(passed, accepted)
        sim_call(load_scene, 1, 0, 0, 1)
        empty = SceneProgram((0,)*64, (), (), (0,)*1081, self.image, 1, {})
        result, writes = self.load(empty.to_bytes())
        self.assertTrue(result.ready)
        self.assertFalse(result.error)
        self.assertEqual((writes['event'], writes['font']), ([], []))


if __name__ == '__main__':
    unittest.main()
