"""Real shared-consumer FSMs with a deterministic, read-only file-service model."""
import struct
import unittest
from unittest.mock import patch
import importlib.util

if importlib.util.find_spec('pypeline') is None:
    raise unittest.SkipTest('Run native FPGA checks through scripts/test.py --hardware')

import pypeline as p
from hardware import file_bus as bus
from hardware.mini_filesystem import file_bank_read_t, file_read_t
from hardware import anana_font_v2_data as reference
from programming.mini_filesystem import content_id
from fpga.scene_assets import load_shared_font, load_shared_scene, collect_reload
from fpga.scene_compile import SceneProgram
from fpga.font_v2 import FontImage
from hardware.live_flash import live_flash_application_t, live_flash_control
from hardware.live_flash_protocol import BEGIN, RELOAD
from fpga.scene_live import register_status


class ReloadAcknowledgementTests(unittest.TestCase):
    def setUp(self):
        p.sim_reset()

    def tick(self, *, font_done=0, scene_done=0, error=0, command=0, reload=0):
        status = p.sim_call(collect_reload, reload, font_done, scene_done)
        application = p.sim_call(register_status, live_flash_application_t(
            ready=1, busy=status.busy, quiescent=1, done=status.done,
            error=error and not status.busy), reload)
        return p.sim_call(live_flash_control, command, application)

    def test_mailbox_waits_for_both_clients_and_counts_one_activation(self):
        for _ in range(4):
            self.tick()
        self.tick(font_done=1)
        for _ in range(8):
            out = self.tick(command=BEGIN)
            self.assertTrue(out.busy)
            self.assertFalse(out.granted)
            self.assertEqual(out.generation, 0)
        self.tick(scene_done=1)
        for _ in range(5):
            out = self.tick()
        self.assertFalse(out.busy)
        self.assertEqual(out.generation, 1)
        self.tick(command=BEGIN)
        self.tick()
        self.assertTrue(self.tick().granted)
        request = self.tick(command=RELOAD)
        self.assertTrue(request.reload)
        self.tick(reload=1)
        self.tick(font_done=1, error=1)
        for _ in range(8):
            out = self.tick(error=1)
            self.assertTrue(out.busy)
            self.assertEqual(out.generation, 1)
        self.tick(scene_done=1, error=1)
        for _ in range(5):
            out = self.tick(error=1)
        self.assertFalse(out.busy)
        self.assertEqual(out.generation, 1)
        self.assertTrue(out.status & 8)


class SceneReloadTests(unittest.TestCase):
    def setUp(self):
        p.sim_reset()
        self.font = FontImage(struct.pack('<1064I', *(reference.FONT_HEADER_WORDS + reference.FONT_WORDS)))
        self.scene = SceneProgram((0,)*64, (), (), (0,)*1081, self.font, 1, {}).to_bytes()
        self.files = [self.font.binary, self.scene]
        self.opens = []
        self.reads = []
        self.owner = self
        self.font_port = p.sim_zero(bus.file_port_t)
        self.scene_port = p.sim_zero(bus.file_port_t)
        self.font_writes = self.scene_writes = 0
        self.completed = 0
        idle_file = p.sim_zero(file_read_t)
        pins = idle_file.flash._replace(cs_n=1, ready=1, quad_enabled=1)
        owner = self

        class Reader:
            def __init__(self):
                self.handle = None
                self.selection = 0
                self.open_wait = 0
                self.delay = 0
                self.stream = None
                self.index = 0

            def __call__(self, dq, opening, start, offset, length, abort, selection, mount_request):
                owner.assertEqual(int(mount_request), 0)
                valid = done = data = busy = error = 0
                if opening:
                    self.selection = int(selection)
                    owner.opens.append(self.selection)
                    self.handle = owner.files[self.selection]
                    self.open_wait = 2
                    self.stream = None
                    busy = 1
                elif self.open_wait:
                    self.open_wait -= 1
                    busy = 1
                elif start:
                    owner.reads.append((self.selection, int(offset), int(length)))
                    if self.handle is None or int(offset)+int(length) > len(self.handle):
                        error = 1
                    else:
                        self.stream = self.handle[int(offset):int(offset)+int(length)]
                        self.index = 0
                        self.delay = 3
                        busy = 1
                elif self.delay:
                    self.delay -= 1
                    busy = 1
                elif self.stream is not None:
                    data = self.stream[self.index]
                    valid = 1
                    self.index += 1
                    done = int(self.index == len(self.stream))
                    busy = int(not done)
                    if done:
                        self.stream = None
                digest = 0 if self.handle is None else int.from_bytes(content_id(self.handle), 'little')
                file = file_read_t(flash=pins, opened=int(self.handle is not None and not self.open_wait),
                    object_type=2+self.selection, length=0 if self.handle is None else len(self.handle),
                    busy=busy, error=error, data=data, valid=valid, done=done)
                return file_bank_read_t(file=file, digest=digest)

        with patch.object(bus, 'make_file_reader_bank', return_value=Reader()) as factory:
            self.arbiter = bus.make_file_arbiter()
            factory.assert_called_once()

    def tick(self, reload=0, clear=0):
        font = p.sim_call(load_shared_font, self.font_port, 1, 0, reload, clear)
        scene = p.sim_call(load_shared_scene, self.scene_port, 1, reload, clear)
        shared = p.sim_call(self.arbiter, 0, font.command, scene.command, 0)
        self.font_port, self.scene_port = shared.font, shared.scene
        status = p.sim_call(collect_reload, reload, font.done, scene.done)
        self.font_writes += int(font.font.write_enable)
        self.scene_writes += int(scene.assets.palette_write or scene.assets.row_write or scene.assets.event_write)
        self.completed += int(status.done)
        self.assertFalse(shared.font.granted and shared.scene.granted)
        return font, scene, shared, status

    def finish(self):
        for _ in range(150000):
            result = self.tick()
            if not any((result[0].busy, result[1].busy, result[2].busy, result[3].busy)):
                return result
        self.fail(f'reload did not complete: opens={self.opens}, last reads={self.reads[-3:]}')

    def test_scene_length_mismatch_rejected_before_any_scene_writes(self):
        # Valid empty-scene header/body with an unexpected trailing event.
        # The file is within the service's size bounds, but the header's
        # event count must still agree with its exact physical length.
        self.files[1] = self.scene + bytes(10)
        font, scene, _, _ = self.finish()
        self.assertTrue(font.font.ready)
        self.assertFalse(scene.assets.ready)
        self.assertTrue(scene.error)
        self.assertEqual(self.scene_writes, 0)
        self.assertEqual(self.opens, [0, 1])
        self.assertEqual(self.completed, 1)

    def test_boot_selective_reload_and_preflight_failure(self):
        font, scene, _, status = self.finish()
        self.assertTrue(font.font.ready and scene.assets.ready)
        self.assertFalse(font.font.error or scene.error)
        self.assertEqual(self.opens, [0, 1])
        self.assertEqual(self.font_writes, 1024)
        self.assertEqual(self.scene_writes, 64+1081)
        self.assertEqual(self.completed, 1)
        # A global invalidation still checks both names, with no RAM writes for
        # content IDs already published. Only one aggregate done is generated.
        before = self.font_writes, self.scene_writes
        self.tick(reload=1, clear=1)
        self.finish()
        self.assertEqual((self.font_writes, self.scene_writes), before)
        self.assertEqual(self.completed, 2)
        # Font-only replacement must not rewrite the scene memories.
        words = list(struct.unpack('<1064I', self.files[0]))
        words[14] = (words[14] + 1) & 31
        words[16] = 0
        words[16] = -sum(words) & 0xffffffff
        self.files[0] = struct.pack('<1064I', *words)
        self.tick(reload=1, clear=1)
        font, scene, _, _ = self.finish()
        self.assertTrue(font.font.ready and scene.assets.ready)
        self.assertEqual(int(font.font.config.spacing), words[14])
        self.assertEqual(self.font_writes, 2048)
        self.assertEqual(self.scene_writes, before[1])
        self.assertEqual(self.completed, 3)
        before = self.font_writes, self.scene_writes
        # Scene-only replacement must not rewrite the font BRAM.
        changed = bytearray(self.scene)
        changed[0x100] = 1
        words = list(struct.unpack_from('<8I', changed))
        words[4] = 1
        struct.pack_into('<8I', changed, 0, *words)
        self.files[1] = bytes(changed)
        self.tick(reload=1, clear=1)
        font, scene, _, _ = self.finish()
        self.assertTrue(font.font.ready and scene.assets.ready)
        self.assertEqual(self.font_writes, before[0])
        self.assertEqual(self.scene_writes, 2*before[1])
        self.assertEqual(self.completed, 4)
        # A bad replacement fails its first pass, preserving the active scene.
        before = self.font_writes, self.scene_writes
        broken = bytearray(self.files[1])
        broken[0x100] ^= 2
        self.files[1] = bytes(broken)
        self.tick(reload=1, clear=1)
        font, scene, _, _ = self.finish()
        self.assertTrue(font.font.ready and scene.assets.ready)
        self.assertTrue(scene.error)
        self.assertFalse(scene.assets.error)
        self.assertEqual((self.font_writes, self.scene_writes), before)
        self.assertEqual(self.completed, 5)


if __name__ == '__main__':
    unittest.main()
