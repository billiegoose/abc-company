#!/usr/bin/env python3
"""Build the checked-in paper offline; fail on errors, timeout or overflow."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def main():
    version = subprocess.check_output(['tectonic', '--version'], text=True, timeout=10).strip()
    env = dict(os.environ, SOURCE_DATE_EPOCH='1797541200')
    with tempfile.TemporaryDirectory(prefix='anana130-paper-') as temp:
        result = subprocess.run(['tectonic', '--only-cached', '--keep-logs', '--outdir', temp,
                                 str(HERE / 'PAPER.tex')], env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        log = (Path(temp) / 'PAPER.log').read_text(errors='replace') if (Path(temp) / 'PAPER.log').exists() else ''
        if result.returncode or re.search(r'Overfull \\[hv]box', log):
            print(result.stdout, file=sys.stderr)
            for match in re.finditer(r'Overfull[^\n]*(?:\n[^\n]*){0,3}', log):
                print(match.group(), file=sys.stderr)
            raise RuntimeError('Paper compilation failed or produced overflow')
        (HERE / 'PAPER.pdf').write_bytes((Path(temp) / 'PAPER.pdf').read_bytes())
    hashes = {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
              for name in ['PAPER.tex', 'PAPER.pdf']}
    (HERE / 'paper-build.json').write_text(json.dumps(dict(compiler=version, sha256=hashes), indent=2) + '\n')
    print(f'{version}: PAPER.pdf built offline without overfull boxes')


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, subprocess.SubprocessError, OSError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
