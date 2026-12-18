#!/usr/bin/env python3
"""Bounded offline registry gate; no setup, network, equipment or optional skips."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
CODE = '''import unittest
suite = unittest.defaultTestLoader.discover('projects/anana-i/tests', pattern='test_subsystem_registry.py')
assert suite.countTestCases() >= 13, 'empty/incomplete registry discovery'
result = unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(not result.wasSuccessful() or bool(result.skipped))
'''


def main():
    try:
        subprocess.run([sys.executable, '-c', CODE], cwd=ROOT, timeout=60, check=True)
    except (OSError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
    print('Subsystem registry, hardware/host vectors and sparse routing PASS')


if __name__ == '__main__':
    main()
