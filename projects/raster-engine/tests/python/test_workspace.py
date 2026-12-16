"""Workspace integration must not depend on an installed sibling tool."""
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch
from compiler.workspace import resolve_tool_root, fpgatool_command, font_root
from compiler.tool import stage

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parent.parent


class WorkspaceTests(unittest.TestCase):
    def test_dependencies_resolve_without_path_from_another_directory(self):
        previous = Path.cwd()
        self.addCleanup(os.chdir, previous)
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'PATH': ''}):
            os.chdir(directory)
            self.assertEqual(resolve_tool_root(), WORKSPACE / 'platform/fpgatool')
            self.assertEqual(fpgatool_command(), str(WORKSPACE / 'fpga'))
            self.assertEqual(font_root(), WORKSPACE / 'projects/font')

    def test_staging_keeps_canonical_rfv2_sources_and_asset_contents(self):
        with patch.dict(os.environ, {'PATH': ''}):
            tool, directory = stage('migration-integration-test')
        self.assertEqual(tool, WORKSPACE / 'platform/fpgatool')
        for name in ('scene_font.py', 'scene_assets.py', 'scene_live.py'):
            self.assertEqual((directory / 'fpga' / name).read_bytes(),
                             (ROOT / 'fpga' / name).read_bytes())
        self.assertEqual((directory / 'fonts/Anana-Regular-v2.bin').read_bytes(),
                         (ROOT / 'fonts/Anana-Regular-v2.bin').read_bytes())
