"""Boot fault priority, mount completion, and complete display scan vectors."""
import unittest
import pypeline as p
from hardware.anana_core import core_boot_policy
from hardware.error_codes import QSPI_QUAD_DISABLED, FILESYSTEM_INVALID_HEADER


class CoreBootTests(unittest.TestCase):
    def setUp(self):
        p.sim_reset()

    def tick(self, done=0, error=0, fault=0, code=0):
        return p.sim_call(core_boot_policy, done, error, fault, code)

    def test_mount_is_issued_once_and_success_latches(self):
        self.assertTrue(self.tick().request)
        for _ in range(4):
            out = self.tick()
            self.assertFalse(out.request or out.ready or out.failed)
        self.tick(done=1)
        for _ in range(4):
            out = self.tick()
            self.assertTrue(out.ready)
            self.assertFalse(out.request or out.failed)
            self.assertEqual(int(out.display.anodes), 15)
        # Subsequent file errors are not boot failures.
        self.assertFalse(self.tick(error=FILESYSTEM_INVALID_HEADER).failed)

    def test_mount_failure_is_terminal_and_display_is_active(self):
        for code in (QSPI_QUAD_DISABLED, FILESYSTEM_INVALID_HEADER):
            with self.subTest(code=code):
                p.sim_reset()
                self.tick(fault=1, code=0x0301)
                self.tick(error=code, fault=1, code=0x0301)
                for _ in range(8):
                    out = self.tick(done=1, error=0x0302, fault=1, code=0x0301)
                    self.assertTrue(out.failed)
                    self.assertFalse(out.ready or out.request)
                    self.assertEqual(int(out.fault_code), code)
                # Both 0101 and 0201 end in digit 1. The high-byte subsystem
                # digit is checked by the full display scan below.
                self.assertEqual(int(out.display.anodes), 14)
                observed = {}
                for _ in range(65536 + 8):
                    out = self.tick()
                    anodes = int(out.display.anodes)
                    if anodes in (14, 13, 11, 7):
                        observed[anodes] = int(out.display.segments)
                    if len(observed) == 4:
                        break
                from hardware.seven_segment_glyphs import hex_to_segments
                expected = {15 ^ (1 << digit): 127 ^ int(p.sim_call(hex_to_segments, (code >> (4 * digit)) & 15)) for digit in range(4)}
                self.assertEqual(observed, expected)
