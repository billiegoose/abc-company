from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nix_quota import quota_plan
from nix_execution import MARGIN, WRITE_MARGIN


class QuotaTests(unittest.TestCase):
    def setUp(self):
        self.quota = dict(project=53001, used_bytes=1024**3, hard_bytes=2*1024**3,
                          used_inodes=100, hard_inodes=200)
        self.extra = 10*1024**3
        self.reserve = 20_000_000_000

    def plan(self, host=None, guest=None, extra=None, inodes=65536):
        return quota_plan(self.quota, self.extra if extra is None else extra, inodes,
                          self.reserve+self.extra+WRITE_MARGIN if host is None else host,
                          self.extra+MARGIN if guest is None else guest, self.reserve)

    def test_exact_boundaries_and_measured_use(self):
        self.assertEqual(self.plan(), dict(project=53001, hard_bytes=11*1024**3,
                                           hard_inodes=65636))

    def test_host_reserve(self):
        with self.assertRaisesRegex(ValueError, 'host reserve'):
            self.plan(host=self.reserve+self.extra+WRITE_MARGIN-1)

    def test_guest_reserve(self):
        with self.assertRaisesRegex(ValueError, 'guest availability'):
            self.plan(guest=self.extra+MARGIN-1)

    def test_invalid_requests(self):
        for extra in (0, -1024, 1025, True):
            with self.assertRaises(ValueError):
                self.plan(extra=extra)
        with self.assertRaises(ValueError):
            self.plan(inodes=0)

    def test_small_build_can_use_smaller_quota(self):
        self.quota['hard_bytes'] = 11*1024**3
        self.assertEqual(self.plan(extra=1024**3)['hard_bytes'], 2*1024**3)


if __name__ == '__main__':
    unittest.main()
