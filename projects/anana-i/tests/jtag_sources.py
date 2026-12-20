"""Exact source provenance for the optional and minimal qualification runs."""
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MANIFEST = HERE / 'jtag-source-validation.json'


def inventory():
    # Reuse the explicit predecessor input inventory (not its result hashes).
    paths = set(json.loads((HERE/'filesystem-validation.json').read_text())['sources'])
    closure = ROOT / 'nix/machines/anana-core/_inputs.nix'
    paths.update(re.findall(r'"([^\"]+\.py)"', closure.read_text()))
    paths.update(str(p.relative_to(ROOT)) for p in (
        closure, ROOT/'nix/machines/anana-core/default.nix',
        ROOT/'platform/fpgatool/tests/test_live_jtag_vhdl.py',
        ROOT/'platform/fpgatool/scripts/run-tests.py',
        ROOT/'platform/fpgatool/native_runtime.py',
        ROOT/'toolchains/fpgatool/toolchain/patches/pipelinec-shared-wire-reader-order.patch',
        *sorted((HERE.parent/'anana_i/jtag').glob('*.py')),
        *sorted(HERE.glob('jtag*.py')),
        *sorted((HERE/'fixtures').glob('jtag*.py')),
        HERE/'test_jtag_transport.py', HERE/'jtag-validation.json',
        HERE/'jtag-fabric-validation.json', HERE/'jtag-minimal-validation.json',
    ))
    return {p: hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in sorted(paths)}


def verify():
    actual = inventory()
    expected = json.loads(MANIFEST.read_text())
    assert actual == expected, 'resident JTAG source inventory differs: ' + ', '.join(
        p for p in sorted(set(actual)|set(expected)) if actual.get(p) != expected.get(p))
    return len(actual)


if __name__ == '__main__':
    if sys.argv[1:] == ['--record']:
        MANIFEST.write_text(json.dumps(inventory(),indent=2,sort_keys=True)+'\n')
    elif sys.argv[1:]:
        sys.exit('usage: jtag_sources.py [--record]')
    print(f'JTAG sources: {verify()} identities match')
