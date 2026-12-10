"""Require exact equality of all published artifacts from independent pack runs."""
import hashlib
import json
from pathlib import Path
import sys


def compare(first, second):
    if first == second:
        raise ValueError('expected independent packing outputs')
    def inventory(root):
        result = {}
        for path in sorted(root.rglob('*')):
            if path.is_symlink() or not (path.is_file() or path.is_dir()):
                raise ValueError(f'unexpected pack output: {path}')
            result[path.relative_to(root).as_posix()] = (
                ('directory',) if path.is_dir() else
                ('file', bool(path.stat().st_mode & 0o100), path.read_bytes()))
        return result
    left, right = map(inventory, (first, second))
    if left != right:
        raise ValueError('independent pack bundles differ: ' + ', '.join(
            k for k in sorted(left.keys() | right.keys()) if left.get(k) != right.get(k)))
    receipt = json.loads((first/'input-receipt.json').read_text())
    bit = (first/'blink.bit').read_bytes()
    identity = json.loads((first/'bitstream-identity.json').read_text())
    digest = hashlib.sha256(bit).hexdigest()
    if identity['bitstreamSha256'] != digest:
        raise ValueError('bitstream identity mismatch')
    if receipt['options']['packTimestampUtc'] != '2000-01-01T00:00:00Z':
        raise ValueError('missing fixed-clock provenance')
    # Use the existing bitstream identity's header evidence, not a second
    # bitstream parser. A coincidental same-second build must not pass.
    header = bytes.fromhex(identity['headerHex'])
    if not bit.startswith(header) or b'2000/01/01\x00' not in header or b'00:00:00\x00' not in header:
        raise ValueError('bitstream does not contain the fixed UTC header timestamp')
    return dict(status='passed', outputs=list(map(str, (first, second))),
                bitstreamSha256=digest, bitstreamBytes=len(bit),
                inputs=receipt['inputs'], files=sorted(left), fullBundleEqual=True)


if __name__ == '__main__':
    out, first, second = map(Path, sys.argv[1:])
    result = compare(first, second)
    out.mkdir()
    (out/'reproducibility.json').write_text(json.dumps(result, indent=2, sort_keys=True)+'\n')
