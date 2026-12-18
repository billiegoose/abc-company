#!/usr/bin/env python3
"""Bounded offline ABI gate; no setup, network, physical access or optional skips."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]


def main():
    mapping = json.loads((HERE/'model-map.json').read_text())
    for module, record in mapping['modules'].items():
        path = HERE.parents[1]/'authority'/f'{module}.lean'
        source = path.read_bytes()
        if hashlib.sha256(source).hexdigest() != record['sha256']:
            raise RuntimeError(f'accepted Lean source changed: {module}')
        for symbol in record['symbols']:
            if not re.search(r'\b(?:def|theorem|structure|inductive) '+symbol+r'\b',source.decode()):
                raise RuntimeError(f'missing mapped symbol: {module}.{symbol}')
    code = '''import unittest
suite=unittest.defaultTestLoader.discover('projects/anana-i/tests',pattern='test_interconnect_v2.py')
assert suite.countTestCases() >= 21, 'empty/incomplete ABI discovery'
r=unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(not r.wasSuccessful() or bool(r.skipped))
'''
    subprocess.run([sys.executable,'-c',code],cwd=ROOT,timeout=60,check=True)
    print('ABI v2 exact vectors, bounded profile and accepted Lean mapping PASS')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(str(error),file=sys.stderr)
        sys.exit(1)
