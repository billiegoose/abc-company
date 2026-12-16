"""Keep compatibility interfaces without reintroducing dependency cycles."""
import ast
import importlib
from pathlib import Path
import unittest

from src import font, glyphs, pipeline, web_font
from src.paths import ROOT, DEFAULT_SOURCE


class ProjectLayoutTests(unittest.TestCase):
    def test_legacy_imports_share_canonical_implementations(self):
        import render_font
        self.assertIs(font.load_glyphs, glyphs.load_glyphs)
        self.assertIs(render_font.load_glyphs, glyphs.load_glyphs)
        self.assertIs(font.AutoKerning, pipeline.AutoKerning)
        self.assertIs(font.AutoKerning, web_font.AutoKerning)
        for name in ('export_preview', 'export_small', 'import_chikarego2'):
            self.assertIs(importlib.import_module(name),
                          importlib.import_module('scripts.' + name))

    def test_font_module_dependencies_are_acyclic(self):
        modules = {p.stem: p for p in (ROOT / 'src').glob('*.py')}
        edges = {name: {node.module for node in ast.walk(ast.parse(p.read_text()))
                        if isinstance(node, ast.ImportFrom) and node.level == 1
                        and node.module in modules}
                 for name, p in modules.items()}
        def visit(name, ancestors):
            self.assertNotIn(name, ancestors, ' -> '.join((*ancestors, name)))
            for dependency in edges[name]:
                visit(dependency, (*ancestors, name))
        for name in modules:
            visit(name, ())

    def test_artwork_aliases_resolve_to_single_source(self):
        self.assertEqual(DEFAULT_SOURCE.parent, ROOT / 'sources/anana')
        for name in ('Anana Regular.aseprite', 'Anana Regular Small.aseprite'):
            self.assertTrue((ROOT / name).is_symlink())
            self.assertEqual((ROOT / name).resolve(), ROOT / 'sources/anana' / name)
            self.assertTrue((ROOT / name).is_file())

    def test_browser_consumers_share_published_assets(self):
        workspace = ROOT.parent.parent
        self.assertEqual((workspace / 'projects/raster-engine/fonts').resolve(), ROOT / 'exports')
        self.assertEqual((workspace / 'platform/filesystem_visualizer/fonts/Anana-Regular.woff2').resolve(),
                         ROOT / 'exports/Anana-Regular.woff2')
