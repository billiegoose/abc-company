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
            self.plan(inodes=-1)

    def test_zero_inode_headroom_removes_limit(self):
        self.assertEqual(self.plan(inodes=0)['hard_inodes'], 0)
        self.quota['hard_inodes'] = 0
        self.assertEqual(self.plan(inodes=0)['hard_inodes'], 0)
        self.assertEqual(self.plan(inodes=0)['hard_bytes'], 11*1024**3)

    def test_unlimited_inode_report_does_not_allow_unlimited_bytes(self):
        from nix_execution import quota_row
        report = '#53001 737112 0 0'
        self.assertEqual(quota_row(report, 53001, allow_unlimited=True), (737112, 0))
        with self.assertRaises(ValueError):
            quota_row(report, 53001)
        with self.assertRaises(ValueError):
            quota_row('#53001 737112 100 0', 53001, allow_unlimited=True)

    def test_small_build_can_use_smaller_quota(self):
        self.quota['hard_bytes'] = 11*1024**3
        self.assertEqual(self.plan(extra=1024**3)['hard_bytes'], 2*1024**3)


class ExternalBackingTests(unittest.TestCase):
    def available(self, host_free, external_free, record):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from nix_quota import available_for_quota
        home = Mock()
        home.stat.return_value.st_dev = 1
        backing = Mock()
        backing.stat.return_value.st_dev = 2
        backing.__str__ = Mock(return_value='/external/podman.raw')
        def usage(path):
            return SimpleNamespace(free=host_free if path is home else external_free)
        with patch('nix_quota.Path.home', return_value=home), patch('nix_quota.shutil.disk_usage', side_effect=usage):
            return available_for_quota(record, backing)

    def record(self):
        return dict(accounting_complete=True, podman_includes_guest_nix=True,
                    podman_backing_path='/external/podman.raw')

    def test_either_volume_limits_the_plan(self):
        for host, external in ((40_000_000_000, 30_000_000_000), (30_000_000_000, 40_000_000_000)):
            self.assertEqual(self.available(host, external, self.record()), 30_000_000_000)

    def test_external_inventory_is_required(self):
        for key in self.record():
            record = self.record()
            del record[key]
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'capacity inventory'):
                self.available(40_000_000_000, 30_000_000_000, record)

    def test_external_reserve_cannot_be_hidden_by_host_free_space(self):
        free = self.available(40_000_000_000, 21_000_000_000, self.record())
        with self.assertRaisesRegex(ValueError, 'host reserve'):
            quota_plan(dict(project=53001, used_bytes=1024, used_inodes=1),
                       1024, 1, free, 10_000_000_000, 20_000_000_000)


if __name__ == '__main__':
    unittest.main()
