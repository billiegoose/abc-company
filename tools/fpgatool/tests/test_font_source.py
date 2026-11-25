"""Font generation supports both imported and standalone checkout layouts."""
from pathlib import Path
import runpy
import tempfile
import unittest


default_font_dir = runpy.run_path(str(
    Path(__file__).resolve().parents[1] / 'scripts/font_source.py'
))['default_font_dir']


class FontSourceTests(unittest.TestCase):
    def test_workspace_foundry_takes_precedence_over_adjacent_checkout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tool = root / 'tools/fpgatool'
            tool.mkdir(parents=True)
            font = root / 'libs/anana-regular'
            font.mkdir(parents=True)
            (font / 'generate_font.py').touch()
            (tool.parent / 'anana-regular').mkdir()
            self.assertEqual(default_font_dir(tool), font)

    def test_standalone_checkout_retains_sibling_default(self):
        with tempfile.TemporaryDirectory() as directory:
            tool = Path(directory) / 'fpgatool'
            tool.mkdir()
            self.assertEqual(default_font_dir(tool), tool.parent / 'anana-regular')

    def test_empty_workspace_directory_does_not_shadow_standalone_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tool = root / 'tools/fpgatool'
            tool.mkdir(parents=True)
            (root / 'libs/anana-regular').mkdir(parents=True)
            self.assertEqual(default_font_dir(tool), tool.parent / 'anana-regular')


if __name__ == '__main__':
    unittest.main()
