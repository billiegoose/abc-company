"""Explicit staged source boundaries and typed route exploration."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from development_build import staged_request, staged_design_files
from recipes import parse_implementation, RecipeError


class StagedDevelopmentTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.tool = self.root/'tools/fpgatool'
        self.pins = self.put('boards/basys3/pins.xdc')
        self.shared = self.put('examples/hardware/shared.py')
        self.impl = dict(synthesis='explicit-registers', bitstream='probe')
        self.acceptance = dict(clocks={'board': 100})

    def put(self, name, data='pass\n'):
        path = self.tool/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data)
        return path

    def request(self, entry, files):
        return staged_request(self.root, entry, files, self.impl, self.acceptance)

    def test_attempt_name_does_not_enter_recipe(self):
        a = self.put('build/first/entry.py')
        b = self.put('build/second/entry.py')
        first, files = self.request(a, [self.shared])
        second, _ = self.request(b, [self.shared])
        self.assertEqual(first, second)
        self.assertEqual(files[first['design']['entry']], a)
        self.assertIn('tools/fpgatool/examples/hardware/shared.py', files)
        self.assertIn('tools/fpgatool/boards/basys3/pins.xdc', files)

    def test_explicit_example_entry_is_not_relocated(self):
        raw, files = self.request(self.shared, [])
        self.assertEqual(raw['design']['entry'], 'tools/fpgatool/examples/hardware/shared.py')
        self.assertEqual(files[raw['design']['entry']], self.shared)

    def test_reject_symlink_outside_root_and_retired_entry(self):
        entry = self.put('build/first/entry.py')
        link = entry.with_name('link.py')
        link.symlink_to(self.shared)
        unrelated = self.put('private.py')
        retired = self.put('examples/kitchen_sink_demo.py')
        for path in (link, unrelated, retired):
            with self.subTest(path=path), self.assertRaises(RecipeError):
                self.request(entry, [path])

    def test_exclude_generated_simulation_receipts_and_bound_size(self):
        entry = self.put('build/first/entry.py')
        self.put('build/first/capture.json')
        self.put('build/first/developer.json')
        self.put('build/first/cache/ignored.py')
        files = staged_design_files(self.root, entry)
        self.assertEqual(files, {entry, self.shared})
        with patch('nix_developer.SOURCE_LIMIT', 1), self.assertRaises(RecipeError):
            self.request(entry, files)

    def test_route_options_are_typed(self):
        raw = dict(self.impl, route={'seed': 2, 'timing_ripup': True, 'timing_weight': 20})
        impl = parse_implementation(raw, 'fpgatool-openxc7')
        self.assertEqual((impl.seed, impl.timing_ripup, impl.timing_weight), (2, True, 20))
        for override in ({'timing_ripup': 1}, {'timing_weight': 0}, {'timing_weight': True}, {'timing_weight': -1}):
            with self.subTest(override=override), self.assertRaises(RecipeError):
                parse_implementation(dict(raw, route={**raw['route'], **override}), 'fpgatool-openxc7')
