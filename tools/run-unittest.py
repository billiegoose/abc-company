#!/usr/bin/env python3
"""Ordinary unittest discovery, rejecting empty and unexpectedly skipped suites."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
suite = unittest.defaultTestLoader.discover('tests')
result = unittest.TextTestRunner(verbosity=2).run(suite)
sys.exit(int(not result.wasSuccessful() or not result.testsRun or bool(result.skipped)))
