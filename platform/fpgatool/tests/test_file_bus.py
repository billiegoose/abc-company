"""Addressed arbitration uses a single real MFS1 engine and immutable handles."""
from unittest.mock import patch
import unittest
import pypeline as p
from hardware import file_bus as bus
from hardware import mini_filesystem as fs
import test_file_reader as reader_tests


class FileBusTests(unittest.TestCase):
    setUp = reader_tests.FileReaderTests.setUp
    entry = reader_tests.FileReaderTests.entry
    def test_addressed_bank_selects_names_and_digest_without_duplicating_reader(self):
        self.entry(0, 'font.bin', b'FONT', kind=2)
        self.entry(1, 'scene.bin', b'SCENE', address=0x250100, kind=3)
        reader = fs.make_file_reader_bank(('font.bin', 'scene.bin'))
        from programming.mini_filesystem import content_id
        for selection, payload, kind in [(0, b'FONT', 2), (1, b'SCENE', 3)]:
            p.sim_call(reader, 0, 1, 0, 0, 1, 0, selection)
            for _ in range(2000):
                out = p.sim_call(reader, 0, 0, 0, 0, 1, 0, selection)
                if out.file.opened and not out.file.busy:
                    self.assertEqual(int(out.digest), int.from_bytes(content_id(payload), 'little'))
                    self.assertEqual(int(out.file.object_type), kind)
                    break
            else:
                self.fail('addressed name lookup did not finish')

    def test_priority_ownership_pause_and_response_routing(self):
        self.entry(0, 'font.bin', b'FONT')
        self.entry(1, 'scene.bin', b'SCENE', address=0x250100, kind=3)
        arbiter = bus.make_file_arbiter('font.bin', 'scene.bin')
        idle = p.sim_zero(bus.file_command_t)
        claim = idle._replace(claim=1)
        for _ in range(4):
            out = p.sim_call(arbiter, 0, claim, claim, 1)
            self.assertFalse(out.font.granted or out.scene.granted)
        p.sim_call(arbiter, 0, claim, claim, 0)
        out = p.sim_call(arbiter, 0, claim, claim, 0)
        self.assertTrue(out.font.granted)
        self.assertFalse(out.scene.granted)
        command = claim._replace(valid=1, operation=bus.OPEN)
        out = p.sim_call(arbiter, 0, command, claim, 0)
        for _ in range(2000):
            out = p.sim_call(arbiter, 0, claim, claim, 0)
            self.assertFalse(out.scene.file.opened or out.scene.file.valid)
            self.assertEqual(int(out.scene.digest), 0)
            if out.font.file.opened and out.font.ready:
                break
        else:
            self.fail('font open did not finish')
        # A completed OPEN does not relinquish the handle between the two reads.
        for _ in range(4):
            self.assertTrue(p.sim_call(arbiter, 0, claim, claim, 0).font.granted)
        p.sim_call(arbiter, 0, claim._replace(release=1), claim, 0)
        p.sim_call(arbiter, 0, idle, claim, 0)
        out = p.sim_call(arbiter, 0, idle, claim, 0)
        self.assertTrue(out.scene.granted)
        self.assertFalse(out.font.granted)
